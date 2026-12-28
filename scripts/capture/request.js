// Run as a one-off client using the demo payment image's own gRPC bindings.
const grpc = require('@grpc/grpc-js');
const loader = require('@grpc/proto-loader');
const { randomBytes } = require('node:crypto');
const { promisify } = require('node:util');
const demo = grpc.loadPackageDefinition(loader.loadSync('demo.proto')).oteldemo;
const cart = new demo.CartService('cart:7070', grpc.credentials.createInsecure());
const checkout = new demo.CheckoutService('checkout:5050', grpc.credentials.createInsecure());

async function order() {
  const userId = 'synthetic-shopper';
  const item = { productId: 'OLJCESPC7Z', quantity: 1 };
  await promisify(cart.addItem.bind(cart))({ userId, item }, { deadline: Date.now() + 10000 });

  const trace = randomBytes(16).toString('hex');
  const parent = randomBytes(8).toString('hex');
  const metadata = new grpc.Metadata();
  metadata.set('traceparent', `00-${trace}-${parent}-01`);
  metadata.set('baggage', 'synthetic_request=true');
  const request = {
    userId, userCurrency: 'USD', email: 'shopper@example.invalid',
    address: { streetAddress: '1 Test St', city: 'Demo', state: 'CA', country: 'US', zipCode: '00000' },
    creditCard: {
      creditCardNumber: '42'.repeat(8), creditCardCvv: 123,
      creditCardExpirationMonth: 12, creditCardExpirationYear: new Date().getFullYear() + 1,
    },
  };
  let reply;
  try {
    reply = await promisify(checkout.placeOrder.bind(checkout))(
      request, metadata, { deadline: Date.now() + 20000 },
    );
  } catch (error) {
    if (!Number.isInteger(error.code)) throw error;
    process.stdout.write(JSON.stringify({ trace, parent, grpc: error.code }));
    return;
  }
  const { orderId, items } = reply.order;
  if (!orderId || items.length !== 1 || items[0].item.productId !== item.productId ||
      items[0].item.quantity !== item.quantity) {
    throw new Error('Unexpected order response');
  }
  process.stdout.write(JSON.stringify({ trace, parent, orderId }));
}

order().catch(error => {
  console.error('Synthetic request failed. gRPC status', error.code ?? 'unknown');
  process.exitCode = 1;
}).finally(() => {
  cart.close();
  checkout.close();
});

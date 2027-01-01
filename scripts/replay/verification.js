"use strict";

// Simulated identifiers occupy a separate namespace from recorded aliases.
function simulationId(prefix) {
  const [id] = crypto.getRandomValues(new Uint32Array(1));
  return prefix + "-" + id.toString(16).padStart(8, "0");
}

function paymentService(address) {
  const observations = [];
  return {
    address,
    observations,
    charge(trace, parent) {
      observations.push({
        trace, parent, service: "payment", operation: "Charge",
        grpc: 0, synthetic: "test", charged: false,
      });
      return 0;
    },
  };
}

function checkout({ trace, span, target, items }, payment) {
  const call = { trace, span, target };
  if (target === payment.address) {
    call.grpc = payment.charge(trace, span);
  } else {
    call.lookup_failed = target.split(":")[0];
    call.grpc = 14;
  }
  const receipt = call.grpc === 0
    ? { trace, grpc: 0, order: simulationId("ord"), items }
    : { trace, grpc: 13 };
  return { receipt, call };
}

function matches(record, expected) {
  return record && Object.keys(record).length === Object.keys(expected).length &&
    Object.entries(expected).every(([key, value]) => Object.hasOwn(record, key) && record[key] === value);
}

// Require one complete set of observations for the request we issued.
// Extra fields (for example a lookup error alongside success) require review.
function assessRecovery(request, evidence) {
  const { trace, span, target, items } = request ?? {};
  const { receipt, call, payments } = evidence ?? {};
  if (!matches(request, { trace, span, target, items: 1 }) ||
      typeof trace !== "string" || !/^sim-[0-9a-f]{8}$/.test(trace) ||
      typeof span !== "string" || !/^rpc-[0-9a-f]{8}$/.test(span) ||
      typeof target !== "string" || !target) {
    return { verified: false, reason: "A fresh test request is required." };
  }
  if (!matches(evidence, { receipt, call, payments })) {
    return { verified: false, reason: "Review the records. The check returned an unexpected set of observations." };
  }
  if (matches(receipt, { trace, grpc: 13 }) &&
      matches(call, { trace, span, target, grpc: 14, lookup_failed: target.split(":")[0] }) &&
      Array.isArray(payments) && !payments.length) {
    return { verified: false, lookupFailed: true, reason: "Checkout failed again. It still cannot resolve the payment address." };
  }
  if (!matches(receipt, { trace, grpc: 0, order: receipt?.order, items }) ||
      typeof receipt.order !== "string" || !/^ord-[0-9a-f]{8}$/.test(receipt.order) ||
      !matches(call, { trace, span, target, grpc: 0 })) {
    return { verified: false, reason: "Review the checkout response and Charge call. They do not confirm a successful order." };
  }
  if (Array.isArray(payments) && !payments.length) {
    return { verified: false, missingPayment: true, reason: "Checkout returned an order. A matching payment record is still needed." };
  }
  if (!Array.isArray(payments) || payments.length !== 1 || !matches(payments[0], {
    trace, parent: span, service: "payment", operation: "Charge",
    grpc: 0, synthetic: "test", charged: false,
  })) {
    return { verified: false, reason: "Checkout returned an order. Review payment evidence before closing the incident." };
  }
  return { verified: true, reason: "Checkout returned a one-item order. Payment handled the same test call without charging." };
}

function checkRecovery(target, configured, withholdPayment) {
  const request = { trace: simulationId("sim"), span: simulationId("rpc"), target, items: 1 };
  const payment = paymentService(configured);
  const evidence = checkout(request, payment);
  const withheld = withholdPayment && payment.observations.length > 0;
  evidence.payments = withheld ? [] : payment.observations;
  return { request, evidence, withheld, ...assessRecovery(request, evidence) };
}

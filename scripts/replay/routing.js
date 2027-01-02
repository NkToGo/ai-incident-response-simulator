"use strict";

// The builder validates the recording. Only offer changes when the visible
// evidence links the failed lookup, selected address and log to one order.
function routingScope(view) {
  const { trace, records } = view;
  const order = records.order?.data;
  const call = records.call?.data;
  const dial = records.dial?.data;
  const log = records.log?.data;
  const receipt = records.receipt?.data;
  if (!trace || !order || !call || !dial || !log || records.server ||
      receipt?.trace !== trace || receipt.span !== order.parent || receipt.grpc !== 13 ||
      ![order, call, dial, log].every(row => row.trace === trace) ||
      call.parent !== order.span || dial.span !== order.span || log.span !== order.span ||
      call.grpc !== 14 || !call.lookup_failed || !dial.target || !log["server.address"] ||
      dial.target.split(":")[0].toLowerCase() !== call.lookup_failed.toLowerCase()) return null;

  const source = JSON.stringify(Object.values(records).map(record => record.data));
  return { trace, call: call.span, target: dial.target, configured: log["server.address"], source };
}

function proposeChange(scope, action) {
  switch (action) {
    case "route":
      return { action, title: "Restore the route", target: scope.configured, restarts: 0 };
    case "restart":
      return { action, title: "Restart payment", target: scope.target, restarts: 1 };
    default:
      return null;
  }
}

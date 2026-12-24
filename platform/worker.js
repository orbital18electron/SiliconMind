import { generate, search } from "./solver.mjs";
let session;
onmessage = ({ data }) => {
  try {
    if (data.config) {
      const { count, mode, seed, start, method } = data.config;
      const circuit = generate(count, mode, seed);
      session = search(circuit, start, method);
      postMessage({ circuit, initial: session.initial, ...session.advance(0) });
    } else postMessage(session.advance(data.batch));
  } catch (error) {
    postMessage({ error: error.message });
  }
};

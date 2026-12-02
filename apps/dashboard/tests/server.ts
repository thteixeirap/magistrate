import { setupServer } from "msw/node";

/** The simulated API: tests add handlers with `server.use(...)`; nothing reaches the network. */
export const server = setupServer();

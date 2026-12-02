/** Where the browser finds the Magistrate API (`magistrate-api serve`). */
export const API_BASE = (
  process.env.NEXT_PUBLIC_MAGISTRATE_API ?? "http://127.0.0.1:8000"
).replace(/\/+$/, "");

import { http, HttpResponse } from "msw";
import { describe, expect, it } from "vitest";
import { server } from "../../tests/server";
import { API, get } from "../../tests/render";
import { api, ApiError } from "./api";

describe("api", () => {
  it("reads the suites with a GET", async () => {
    server.use(get("/suites", { suites: [] }));
    await expect(api.listSuites()).resolves.toEqual({ suites: [] });
  });

  it("asks the history of a suite with the limit and escapes the name", async () => {
    let seen = "";
    server.use(
      http.get(`${API}/suites/:name/history`, ({ request }) => {
        seen = new URL(request.url).pathname + new URL(request.url).search;
        return HttpResponse.json({ suite: "a b", runs: [] });
      }),
    );
    await api.history("a b");
    expect(seen).toBe("/suites/a%20b/history?limit=200");
  });

  it("sends only GET requests", async () => {
    const methods: string[] = [];
    server.use(
      http.all(`${API}/*`, ({ request }) => {
        methods.push(request.method);
        return HttpResponse.json({});
      }),
    );
    await api.listSuites();
    await api.compare("A", "B");
    await api.getRun("A");
    expect(new Set(methods)).toEqual(new Set(["GET"]));
  });

  it("raises the detail of the API as the message", async () => {
    server.use(get("/runs/X", { detail: "run X not found" }, 404));
    await expect(api.getRun("X")).rejects.toMatchObject({ status: 404, message: "run X not found" });
  });

  it("reports an unreachable API with status 0 and the address", async () => {
    server.use(http.get(`${API}/suites`, () => HttpResponse.error()));
    const error = await api.listSuites().catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).unreachable).toBe(true);
    expect((error as ApiError).message).toContain(API);
  });
});

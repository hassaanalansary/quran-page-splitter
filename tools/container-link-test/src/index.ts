import { hasTestToken } from "./test-token.ts";

export { LinkTest } from "./link-test.ts";

/** POST /start?link=access|ssh&hours=4   GET /report   POST /stop */
export default {
  async fetch(request, env, ctx) {
    if (!hasTestToken(request, env.TEST_TOKEN)) {
      return new Response("Wrong or missing token\n", { status: 401 });
    }

    // One test at a time, in the EU like the droplet: distance is part of what is measured.
    const linkTest = ctx.exports.LinkTest.jurisdiction("eu").getByName("link-test");
    const url = new URL(request.url);

    switch (`${request.method} ${url.pathname}`) {
      case "POST /start": {
        const link = url.searchParams.get("link") ?? "access";
        const hours = Number(url.searchParams.get("hours") ?? "4");
        if ((link !== "access" && link !== "ssh") || !(hours > 0 && hours <= 5)) {
          return new Response("link is access or ssh, hours is above 0 and at most 5\n", { status: 400 });
        }
        return Response.json(await linkTest.startTest(link, hours));
      }
      case "GET /report":
        return Response.json(await linkTest.readReport());
      case "POST /stop":
        return Response.json(await linkTest.stopTest());
      default:
        return new Response("Not found\n", { status: 404 });
    }
  },
} satisfies ExportedHandler<Env>;

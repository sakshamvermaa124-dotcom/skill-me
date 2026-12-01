// Vercel Routing Middleware: reports AI / search crawler hits to DataFast "Bot traffic".
//
// Uses DataFast's direct HTTP endpoint instead of the @datafast/ai-crawl npm package,
// because this static site ships without package.json (see .vercelignore), so Vercel
// never installs npm dependencies for it.
//
// It never blocks or alters the response: tracking runs in waitUntil, failures are
// swallowed, and returning undefined lets Vercel serve the static file as usual.

const WEBSITE_ID = "dfid_iSi0guhrlt5YMqtbnGBQs";
const ENDPOINT = "https://datafa.st/api/ai-crawls";

// Cheap local pre-filter so human traffic never triggers a network call.
// DataFast reclassifies the user agent server-side; this list only needs to be broad.
const CRAWLER_HINTS = [
  "bot", "crawler", "spider", "slurp", "chatgpt", "gptbot", "openai", "claude",
  "anthropic", "perplexity", "bing", "google", "applebot", "bytespider", "ccbot",
  "meta-externalagent", "facebookexternalhit", "amazonbot", "duckassist", "mistral",
  "cohere", "youbot", "diffbot", "petalbot", "timpibot", "omgili", "ai2bot",
];

type WaitUntil = (promise: Promise<unknown>) => void;

function resolveWaitUntil(context: unknown): WaitUntil | undefined {
  const fromContext = (context as { waitUntil?: WaitUntil } | undefined)?.waitUntil;
  if (typeof fromContext === "function") return fromContext.bind(context);
  // Fallback used by @vercel/functions on the Node.js runtime.
  const store = (globalThis as Record<symbol, any>)[Symbol.for("@vercel/request-context")];
  const fromStore = store?.get?.()?.waitUntil;
  return typeof fromStore === "function" ? fromStore : undefined;
}

export default function middleware(request: Request, context?: unknown) {
  try {
    if (request.method !== "GET" && request.method !== "HEAD") return;

    const userAgent = request.headers.get("user-agent") || "";
    const ua = userAgent.toLowerCase();
    if (!ua || !CRAWLER_HINTS.some((hint) => ua.includes(hint))) return;

    const url = new URL(request.url);
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    const token = process.env.DATAFAST_BOT_TOKEN;
    if (token) headers.Authorization = `Bearer ${token}`;

    const body = JSON.stringify({
      websiteId: WEBSITE_ID,
      domain: url.hostname,
      // Query string deliberately dropped: offer/ref codes and other params stay private.
      href: `${url.origin}${url.pathname}`,
      ai: {
        userAgent,
        // Vercel sets x-real-ip itself and overwrites client-supplied values.
        ip: request.headers.get("x-real-ip") || undefined,
        source: "server_middleware",
      },
    });

    const send = fetch(ENDPOINT, {
      method: "POST",
      headers,
      body,
      signal: AbortSignal.timeout(1500),
    })
      .then(async (res) => {
        // One line per crawler hit (humans never reach here) so Vercel logs show delivery.
        const reply = await res.json().catch(() => ({}));
        console.log(`datafast-crawl ${res.status} ${reply.reason || (reply.tracked ? "tracked" : "")} ${url.pathname}`);
      })
      .catch((err) => console.log(`datafast-crawl error ${err?.name || err} ${url.pathname}`));

    resolveWaitUntil(context)?.(send);
  } catch {
    // Analytics must never break a page.
  }
}

export const config = {
  runtime: "nodejs",
  // Skip obvious static assets. robots.txt, llms*.txt, sitemap.xml and HTML pages stay tracked.
  matcher: [
    "/((?!assets/|.*\\.(?:css|js|png|jpe?g|webp|gif|svg|ico|woff2?|webmanifest|mp4|pdf)$).*)",
  ],
};

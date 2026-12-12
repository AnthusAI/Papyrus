import assert from "node:assert/strict";
import { existsSync, readFileSync, readdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { test } from "node:test";
import { compileRedirectFunctionSource, stripFunctionComments, edgeRulesFromSettings, negotiatesMarkdown, usesDirectoryTwins, usesStoryIdAddress, usesDraftPreviews, readEdgeConfig } from "../amplify/publication/redirect-rules";

const source = readFileSync(
  resolve(dirname(fileURLToPath(import.meta.url)), "../amplify/publication/redirect-and-index.js"),
  "utf8",
);

type EdgeResponse = { statusCode?: number; headers?: { location: { value: string } }; uri?: string };
type Run = { negotiateMarkdown?: boolean; directoryTwins?: boolean; storyAddressId?: boolean; accept?: string; wwwRedirect?: boolean; host?: string; querystring?: Record<string, { value: string }> };

/** Runs the CloudFront Function source: it keeps no redirect store and looks nothing up. */
async function run(rules: ReturnType<typeof edgeRulesFromSettings>, uri: string, options: Run = {}): Promise<EdgeResponse> {
  const compiled = compileRedirectFunctionSource(source, rules, { negotiateMarkdown: options.negotiateMarkdown, directoryTwins: options.directoryTwins, wwwRedirect: options.wwwRedirect, storyAddressId: options.storyAddressId })
    .concat("\nreturn handler;");
  const handler = new Function(compiled)();
  const headers: Record<string, { value: string }> = {};
  if (options.accept !== undefined) headers.accept = { value: options.accept };
  if (options.host !== undefined) headers.host = { value: options.host };
  return handler({ request: { uri, headers, querystring: options.querystring ?? {} } });
}

const settings = {
  urls: { style: "directory" },
  redirects: {
    patterns: [
      { pattern: "^/blog/page/(\\d+)/$", to: "/articles/page/$1/" },
      { pattern: "^/blog/([^/]+)/$", to: "/articles/$1/", status: 301 },
      { pattern: "^/biased-decisions/.*$", to: "/" },
    ],
  },
};
const rules = edgeRulesFromSettings(settings);

// The same table is asserted from Python in procedures/newsroom/tests/test_standard_frontend_redirects.py.
const cases: [string, string | null][] = [
  ["/blog/page/3/", "/articles/page/3/"],
  ["/blog/hello/", "/articles/hello/"],
  ["/biased-decisions/a/b", "/"],
  ["/articles/hello.html", "/articles/hello/"],
  ["/404.html", null],
  ["/articles/hello/", null],
  ["/about", "/about/"],
  ["/articles/hello", "/articles/hello/"],
  ["/404", null],
  ["/", null],
  ["/index.html", null],
  ["/articles/index.html", null],
  ["/articles/page/2/index.html", null],
  ["/myindex.html", "/myindex/"],
  ["/sitemap.xml", null],
  ["/_plugins/papyrus-search.js", null],
];

for (const [uri, expected] of cases) {
  test(`pattern redirect ${uri}`, async () => {
    const response = await run(rules, uri);
    if (expected === null) {
      assert.equal(response.statusCode, undefined);
    } else {
      assert.equal(response.statusCode, 301);
      assert.equal(response.headers?.location.value, expected);
    }
  });
}

test("the function keeps no redirect store: no KeyValueStore import and no lookup in the source", () => {
  assert.doesNotMatch(source, /cloudfront|kvs|KeyValueStore|storeKey|crypto/i);
});

test("a retired Story's address and an old slug-shaped address are plain paths, never redirected", async () => {
  const retired = await run(rules, "/articles/ffffffff/any-slug/", { directoryTwins: true });
  assert.equal(retired.statusCode, undefined);
  assert.equal(retired.uri, "/articles/ffffffff/any-slug/index.html");
  const moved = await run(rules, "/articles/old-slug/", { directoryTwins: true });
  assert.equal(moved.statusCode, undefined);
  assert.equal(moved.uri, "/articles/old-slug/index.html");
});

test("the 404 page is reachable at /404", async () => {
  assert.equal((await run(rules, "/404")).uri, "/404.html");
});

test("with no rules the source is unchanged and plain paths still get an index document", async () => {
  assert.equal(compileRedirectFunctionSource(source, []), source);
  assert.equal((await run([], "/about/")).uri, "/about/index.html");
});

const MARKDOWN_CASES: [string, string | undefined, boolean, string][] = [
  ["/about/", "text/markdown", true, "/about/index.md"],
  ["/about/", "text/markdown, text/html;q=0.5", true, "/about/index.md"],
  ["/", "text/markdown", true, "/index.md"],
  ["/articles/x.html", "text/markdown;q=0.9, text/html;q=0.8", true, "/articles/x.md"],
  ["/about/", "text/html, text/markdown;q=0.5", true, "/about/index.html"],
  ["/about/", "text/html,application/xhtml+xml,*/*;q=0.8", true, "/about/index.html"],
  ["/about/", "*/*", true, "/about/index.html"],
  ["/about/", "text/markdown;q=0", true, "/about/index.html"],
  ["/about/", undefined, true, "/about/index.html"],
  ["/404.html", "text/markdown", true, "/404.html"],
  ["/feed.xml", "text/markdown", true, "/feed.xml"],
  ["/css/site.css", "text/markdown", true, "/css/site.css"],
  ["/about/", "text/markdown", false, "/about/index.html"],
];

for (const [uri, accept, negotiate, expected] of MARKDOWN_CASES) {
  test(`markdown negotiation ${uri} Accept=${accept} enabled=${negotiate}`, async () => {
    const response = await run([], uri, { negotiateMarkdown: negotiate, accept });
    assert.equal(response.uri, expected);
  });
}

test("a site opts into negotiation by being a standard front end site unless it turns markdown off", () => {
  assert.equal(negotiatesMarkdown({ site: { name: "x" } }), true);
  assert.equal(negotiatesMarkdown({ site: { name: "x" }, agents: { markdown: false } }), false);
  assert.equal(negotiatesMarkdown({}), false);
});

const TWIN_CASES: [string, boolean, string][] = [
  ["/about.md", true, "/about/index.md"],
  ["/decisions/amazon-strands-decider-2b.md", true, "/decisions/amazon-strands-decider-2b/index.md"],
  ["/posts/the-diagram.md", true, "/posts/the-diagram/index.md"],  // under a base path the prefix is just part of the path
  ["/index.md", true, "/index.md"],
  ["/about/index.md", true, "/about/index.md"],
  ["/posts/index.md", true, "/posts/index.md"],
  ["/about/", true, "/about/index.html"],
  ["/feed.xml", true, "/feed.xml"],
  ["/llms.txt", true, "/llms.txt"],
  ["/about.md", false, "/about.md"],
];

for (const [uri, directory, expected] of TWIN_CASES) {
  test(`bare markdown twin ${uri} directoryTwins=${directory}`, async () => {
    const response = await run([], uri, { directoryTwins: directory });
    assert.equal(response.uri, expected);
  });
}

test("Accept: text/markdown still serves /x/ from /x/index.md with directory twins on", async () => {
  const response = await run(rules, "/about/", { negotiateMarkdown: true, directoryTwins: true, accept: "text/markdown" });
  assert.equal(response.uri, "/about/index.md");
});

test("directory twins follow urls.style directory and agents.markdown", () => {
  assert.equal(usesDirectoryTwins({ site: {}, urls: { style: "directory" } }), true);
  assert.equal(usesDirectoryTwins({ site: {}, urls: { style: "html" } }), false);
  assert.equal(usesDirectoryTwins({ site: {}, urls: { style: "directory" }, agents: { markdown: false } }), false);
  assert.equal(usesDirectoryTwins({ urls: { style: "directory" } }), false);
  assert.equal(readEdgeConfig(undefined).directoryTwins, false);
});

test("the compiled function stays within the CloudFront Functions size limit", () => {
  const compiled = stripFunctionComments(compileRedirectFunctionSource(source, rules, { negotiateMarkdown: true, directoryTwins: true, wwwRedirect: true, storyAddressId: true }));
  assert.ok(Buffer.byteLength(compiled) < 10 * 1024);
  assert.ok(!/^\s*\/\//m.test(compiled), "whole-line comments are stripped from the deployed source");
});

test("with urls.storyAddress id, any slug after the id is rewritten to the id page, never redirected", async () => {
  for (const [uri, expected] of [
    ["/articles/0a1b2c3d/any-slug/", "/articles/0a1b2c3d/index.html"],
    ["/articles/0a1b2c3d/another-slug/index.html", "/articles/0a1b2c3d/index.html"],
    ["/articles/0a1b2c3d/any-slug/index.md", "/articles/0a1b2c3d/index.md"],
    ["/articles/0a1b2c3d/any-slug.md", "/articles/0a1b2c3d/index.md"],
    ["/articles/0a1b2c3d/", "/articles/0a1b2c3d/index.html"],
    ["/articles/hello/", "/articles/hello/index.html"],
  ]) {
    const response = await run(rules, uri, { directoryTwins: true, storyAddressId: true });
    assert.equal(response.statusCode, undefined, uri);
    assert.equal(response.uri, expected, uri);
  }
});

test("without the setting a slug address after an id is a plain path", async () => {
  const response = await run(rules, "/articles/0a1b2c3d/any-slug/", { directoryTwins: true });
  assert.equal(response.uri, "/articles/0a1b2c3d/any-slug/index.html");
});

test("urls.storyAddress is read from the settings and only slug or id is accepted", () => {
  assert.equal(usesStoryIdAddress({ urls: { storyAddress: "id" } }), true);
  assert.equal(usesStoryIdAddress({ urls: { storyAddress: "slug" } }), false);
  assert.equal(usesStoryIdAddress({ urls: {} }), false);
  assert.throws(() => usesStoryIdAddress({ urls: { storyAddress: "uuid" } }), /storyAddress/);
  assert.equal(readEdgeConfig(undefined).storyAddressId, false);
});

test("urls.draftPreviews is on by default on an id site, off on a slug site, and only true or false is accepted", () => {
  assert.equal(usesDraftPreviews({ urls: { storyAddress: "id" } }), true);
  assert.equal(usesDraftPreviews({ urls: { storyAddress: "id", draftPreviews: false } }), false);
  assert.equal(usesDraftPreviews({ urls: { storyAddress: "slug" } }), false);
  assert.throws(() => usesDraftPreviews({ urls: { storyAddress: "id", draftPreviews: "no" as unknown as boolean } }), /draftPreviews/);
});

// Accept: text/markdown is a URI rewrite to the page's twin, the same object the page actions copy and link and llms.txt lists.
// It never converts or serves HTML as Markdown, so whatever the twin holds (Markus, directives intact) is what an agent gets.
// Every page of the golden sites that has a twin is checked against the real tree.
for (const [site, directoryTwins] of [["flat", false], ["sectioned", true]] as const) {
  const golden = resolve(dirname(fileURLToPath(import.meta.url)), `../features_backend/fixtures/standard-site/${site}/expected`);
  const pages = listFiles(golden).filter((file) => file.endsWith(".html") && file !== "404.html")
    .filter((file) => existsSync(resolve(golden, file.slice(0, -".html".length) + ".md")));
  test(`negotiated Markdown for every page of the ${site} site is its twin file`, async () => {
    assert.ok(pages.length >= 2, `${pages.length} golden pages have a twin`);
    for (const file of pages) {
      const uri = file.endsWith("index.html") ? "/" + file.slice(0, -"index.html".length) : "/" + file;
      const twin = "/" + file.slice(0, -".html".length) + ".md";
      const response = await run([], uri, { negotiateMarkdown: true, directoryTwins, accept: "text/markdown" });
      assert.equal(response.uri, twin, uri);
    }
  });
}

function listFiles(directory: string, prefix = ""): string[] {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) =>
    entry.isDirectory() ? listFiles(resolve(directory, entry.name), `${prefix}${entry.name}/`) : [`${prefix}${entry.name}`],
  );
}

test("with wwwRedirect, www.<host> is sent to <host> with a 301, keeping the path and query", async () => {
  const response = await run([], "/articles/x/", { wwwRedirect: true, host: "www.example.test", querystring: { a: { value: "1" }, b: { value: "" } } });
  assert.equal(response.statusCode, 301);
  assert.equal(response.headers?.location.value, "https://example.test/articles/x/?a=1&b");
});

test("with wwwRedirect, the apex host is served as usual", async () => {
  const response = await run([], "/about/", { wwwRedirect: true, host: "example.test" });
  assert.equal(response.uri, "/about/index.html");
});

test("without wwwRedirect, a www host is served as usual", async () => {
  const response = await run([], "/about/", { host: "www.example.test" });
  assert.equal(response.uri, "/about/index.html");
});

import cf from "cloudfront";
import crypto from "crypto";

const redirectStore = cf.kvs();

// A KeyValueStore key is at most 512 bytes: a longer path is written and looked up as "h:" plus the SHA-256 hex of the
// path. src/papyrus_content/edge_routes.py (store_key) and the redirect writer do the same; the golden cases pin both.
const MAX_STORE_KEY_BYTES = 512;

function utf8Length(text) {
  let length = 0;
  for (let index = 0; index < text.length; index += 1) {
    const code = text.charCodeAt(index);
    if (code < 0x80) {
      length += 1;
    } else if (code < 0x800) {
      length += 2;
    } else if (code >= 0xd800 && code < 0xdc00) {
      length += 4;
      index += 1;
    } else {
      length += 3;
    }
  }
  return length;
}

function storeKey(path) {
  if (utf8Length(path) <= MAX_STORE_KEY_BYTES) {
    return path;
  }
  return "h:" + crypto.createHash("sha256").update(path).digest("hex");
}

async function lookUpRedirectTarget(uri) {
  try {
    const target = await redirectStore.get(storeKey(uri));
    return target ? String(target) : null;
  } catch (error) {
    return null;
  }
}

function rewriteToIndexDocument(uri) {
  if (uri === "/404") {
    return "/404.html";
  }
  if (uri.endsWith("/")) {
    return uri + "index.html";
  }
  const lastSegment = uri.substring(uri.lastIndexOf("/") + 1);
  if (lastSegment.indexOf(".") === -1) {
    return uri + "/index.html";
  }
  return uri;
}

// Pattern redirects: data from the site's projection.json, spliced between the markers at deploy
// time by redirect-rules.ts. Each rule is {p: regex, t: target with $1..$9, s: status, x: excluded paths}.
const patternRules = /*PAPYRUS_PATTERN_RULES*/[]/*END_PAPYRUS_PATTERN_RULES*/;

function lookUpPatternRedirect(uri) {
  for (let index = 0; index < patternRules.length; index += 1) {
    const rule = patternRules[index];
    if (rule.x.indexOf(uri) !== -1) {
      continue;
    }
    const match = new RegExp(rule.p).exec(uri);
    if (match !== null) {
      return {
        status: rule.s,
        target: rule.t.replace(/\$([0-9])/g, function (whole, group) {
          return match[Number(group)] || "";
        }),
      };
    }
  }
  return null;
}

// Content negotiation for agents: when the site publishes Markdown twins (standard front end, agents.markdown), a request
// whose Accept header prefers text/markdown over text/html is rewritten to the .md object before the cache lookup. The
// flag is spliced in by redirect-rules.ts at deploy time.
const negotiateMarkdown = /*PAPYRUS_NEGOTIATE_MARKDOWN*/false/*END_PAPYRUS_NEGOTIATE_MARKDOWN*/;

function qualityOf(accept, mediaType) {
  let quality = 0;
  const parts = accept.toLowerCase().split(",");
  for (let index = 0; index < parts.length; index += 1) {
    const fields = parts[index].split(";");
    if (fields[0].trim() !== mediaType) {
      continue;
    }
    quality = 1;
    for (let field = 1; field < fields.length; field += 1) {
      const pair = fields[field].trim();
      if (pair.indexOf("q=") === 0) {
        quality = Number(pair.substring(2));
        if (isNaN(quality)) {
          quality = 0;
        }
      }
    }
  }
  return quality;
}

function prefersMarkdown(request) {
  const header = request.headers && request.headers.accept;
  if (!header || !header.value) {
    return false;
  }
  const markdown = qualityOf(header.value, "text/markdown");
  return markdown > 0 && markdown > qualityOf(header.value, "text/html");
}

function markdownTwin(uri) {
  if (uri === "/404.html" || uri.length < 6 || uri.substring(uri.length - 5) !== ".html") {
    return null;
  }
  return uri.substring(0, uri.length - 5) + ".md";
}

// Directory-style sites keep a page's twin at /x/index.md, so a bare /x.md is rewritten there. The edge cannot test for
// existence, hence the rule: a last segment <name>.md with a name other than index. A path prefix (a base path) is just
// part of <path>. The flag is spliced in by redirect-rules.ts at deploy time from urls.style.
const directoryTwins = /*PAPYRUS_DIRECTORY_TWINS*/false/*END_PAPYRUS_DIRECTORY_TWINS*/;

function directoryTwin(uri) {
  if (uri.length < 5 || uri.substring(uri.length - 3) !== ".md") {
    return null;
  }
  const lastSegment = uri.substring(uri.lastIndexOf("/") + 1);
  if (lastSegment === "index.md" || lastSegment === ".md") {
    return null;
  }
  return uri.substring(0, uri.length - 3) + "/index.md";
}

// Story addresses by id (urls.storyAddress "id"): a path whose segment is exactly 8 lowercase hex characters followed by
// exactly one more segment, <base>/<id>/<slug>/ (also /index.html, /index.md) or <base>/<id>/<slug>.md, serves the Story
// page at <base>/<id>/ (or <base>/<id>/index.md): the id selects the Story, the slug is decorative. Matched by shape, not by
// segment names, so a language prefix or a translated section name needs no setting here. The flag is spliced in by
// redirect-rules.ts at deploy time.
const storyAddressById = /*PAPYRUS_STORY_ADDRESS_ID*/false/*END_PAPYRUS_STORY_ADDRESS_ID*/;
const publicIdPattern = /^[0-9a-f]{8}$/;

function idRoute(uri) {
  const segments = uri.split("/");
  for (let index = 0; index < segments.length - 1; index += 1) {
    if (!publicIdPattern.test(segments[index])) {
      continue;
    }
    const rest = segments.slice(index + 1);
    const base = segments.slice(0, index + 1).join("/") + "/";
    const slug = rest[0];
    if (rest.length === 2 && slug !== "") {
      if (rest[1] === "" || rest[1] === "index.html") {
        return base;
      }
      if (rest[1] === "index.md") {
        return base + "index.md";
      }
    }
    if (rest.length === 1 && slug.length > 3 && slug !== "index.md" && slug.substring(slug.length - 3) === ".md") {
      return base + "index.md";
    }
  }
  return uri;
}

// A distribution that serves both an apex host and its www twin sends www to the apex. The flag is spliced in by
// redirect-rules.ts at deploy time from publication.distribution.wwwRedirect.
const redirectWww = /*PAPYRUS_WWW_REDIRECT*/false/*END_PAPYRUS_WWW_REDIRECT*/;

function queryStringOf(request) {
  const parts = [];
  const query = request.querystring || {};
  Object.keys(query).forEach(function (name) {
    const entry = query[name];
    const values = entry.multiValue ? entry.multiValue.map(function (item) { return item.value; }) : [entry.value];
    values.forEach(function (value) {
      parts.push(value === "" || value === undefined ? name : name + "=" + value);
    });
  });
  return parts.length === 0 ? "" : "?" + parts.join("&");
}

// A redirect keeps the request's query string (a path on this site only: an absolute target is the rule's own address).
function withQuery(target, request) {
  return target.charAt(0) === "/" && target.indexOf("?") === -1 ? target + queryStringOf(request) : target;
}

function wwwRedirectResponse(request) {
  const header = request.headers && request.headers.host;
  const host = header && header.value ? header.value.toLowerCase() : "";
  if (host.indexOf("www.") !== 0) {
    return null;
  }
  return {
    statusCode: 301,
    statusDescription: "Moved Permanently",
    headers: { location: { value: "https://" + host.substring(4) + request.uri + queryStringOf(request) } },
  };
}

function permanentRedirect(target, request) {
  return {
    statusCode: 301,
    statusDescription: "Moved Permanently",
    headers: { location: { value: withQuery(target, request) } },
  };
}

async function handler(event) {
  const request = event.request;
  if (redirectWww) {
    const wwwResponse = wwwRedirectResponse(request);
    if (wwwResponse !== null) {
      return wwwResponse;
    }
  }
  // Old addresses redirect first, on the address as it was requested.
  const redirectTarget = await lookUpRedirectTarget(request.uri);
  if (redirectTarget !== null) {
    return permanentRedirect(redirectTarget, request);
  }
  if (storyAddressById) {
    const routed = idRoute(request.uri);
    if (routed !== request.uri) {
      // A retired Story redirects for any slug: the store holds its id address.
      const retiredTarget = await lookUpRedirectTarget(routed);
      if (retiredTarget !== null) {
        return permanentRedirect(retiredTarget, request);
      }
      request.uri = routed;
    }
  }
  const patternRedirect = lookUpPatternRedirect(request.uri);
  if (patternRedirect !== null) {
    return {
      statusCode: patternRedirect.status,
      statusDescription: "Moved",
      headers: { location: { value: withQuery(patternRedirect.target, request) } },
    };
  }
  request.uri = rewriteToIndexDocument(request.uri);
  if (directoryTwins) {
    const bareTwin = directoryTwin(request.uri);
    if (bareTwin !== null) {
      request.uri = bareTwin;
    }
  }
  if (negotiateMarkdown && prefersMarkdown(request)) {
    const twin = markdownTwin(request.uri);
    if (twin !== null) {
      request.uri = twin;
    }
  }
  return request;
}

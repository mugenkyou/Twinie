// Static documentation build: docs/**/*.md + nav.json -> dist/**/*.html (+ search-index.json). No framework.
import { readFileSync, writeFileSync, mkdirSync, cpSync, existsSync, rmSync } from "node:fs";
import { dirname, join, posix } from "node:path";
import { fileURLToPath } from "node:url";
import { marked } from "marked";

const ROOT = dirname(fileURLToPath(import.meta.url));
const DIST = join(ROOT, "dist");
const nav = JSON.parse(readFileSync(join(ROOT, "nav.json"), "utf8"));
const read = (p) => readFileSync(join(ROOT, p), "utf8");
const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const slugify = (s) => s.toLowerCase().replace(/<[^>]+>/g, "").replace(/[^\w\s-]/g, "").trim().replace(/\s+/g, "-");

// Values computed from generated data, so prose never hardcodes a count.
const mcp = JSON.parse(read("data/mcp.json"));
const api = JSON.parse(read("data/openapi.json"));
const vars = {
  mcp_tools: mcp.tools.length,
  mcp_resources: mcp.resources.length + mcp.resource_templates.length,
  mcp_prompts: mcp.prompts.length,
  api_operations: Object.values(api.paths).reduce((n, p) => n + Object.keys(p).length, 0),
  api_paths: Object.keys(api.paths).length,
};

function preprocess(md) {
  md = md.replace(/<!--\s*include:\s*(\S+)\s*-->/g, (_, f) => read(join("docs", f)));
  return md.replace(/\{\{(\w+)\}\}/g, (m, k) => { if (!(k in vars)) throw new Error(`unknown variable ${m}`); return vars[k]; });
}
function frontMatter(src) {
  const m = src.match(/^---\n([\s\S]*?)\n---\n/);
  if (!m) return [{}, src];
  const fm = {};
  for (const line of m[1].split("\n")) { const i = line.indexOf(":"); fm[line.slice(0, i).trim()] = line.slice(i + 1).trim(); }
  return [fm, src.slice(m[0].length)];
}

const pages = nav.flatMap((s) => s.pages.map(([slug, title]) => ({ slug, title, section: s.section })));
const index = [];

function renderBody(slug, md) {
  const toc = [];
  const r = new marked.Renderer();
  r.heading = function ({ tokens, depth }) {
    const text = this.parser.parseInline(tokens);
    const id = slugify(text);
    if (depth === 2 || depth === 3) toc.push({ depth, id, text: text.replace(/<[^>]+>/g, "") });
    return `<h${depth} id="${id}"><a class="anchor" href="#${id}" aria-label="Link to this section">#</a>${text}</h${depth}>\n`;
  };
  r.code = ({ text, lang }) => `<div class="code"><button class="copy" type="button">Copy</button><pre><code${lang ? ` class="language-${esc(lang)}"` : ""}>${esc(text)}</code></pre></div>\n`;
  r.table = function (token) {
    const head = token.header.map((c) => `<th>${this.parser.parseInline(c.tokens)}</th>`).join("");
    const rows = token.rows.map((row) => `<tr>${row.map((c, i) => `<td${token.align[i] === "right" ? ' class="num"' : ""}>${this.parser.parseInline(c.tokens)}</td>`).join("")}</tr>`).join("");
    return `<div class="table-wrap"><table><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table></div>\n`;
  };
  r.link = function ({ href, title, tokens }) {
    const text = this.parser.parseInline(tokens);
    let h = href;
    if (!/^(https?:|mailto:|#)/.test(h)) {
      const [p, hash] = h.split("#");
      if (p.endsWith(".md")) h = p.replace(/\.md$/, ".html") + (hash ? "#" + hash : "");
    }
    const ext = /^https?:/.test(h) ? ' rel="noopener" target="_blank"' : "";
    return `<a href="${esc(h)}"${title ? ` title="${esc(title)}"` : ""}${ext}>${text}</a>`;
  };
  r.image = ({ href, title, text }) => {
    const depth = slug.split("/").length;
    const src = /^https?:/.test(href) ? href : "../".repeat(depth) + href.replace(/^\//, "");
    return `<img src="${esc(src)}" alt="${esc(text)}" loading="lazy">`;
  };
  const html = marked.parse(md, { renderer: r, gfm: true });
  return { html, toc };
}


const FONTS = `"Inter","Geist",ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif`;
function topbar(base, active) {
  const l = (h, t, k) => `<a href="${h}"${active === k ? ' aria-current="page"' : ""}>${t}</a>`;
  return `<header class="top"><a class="brand" href="${base}index.html"><img src="${base}public/favicon/favicon.png" alt="" width="24" height="24"><span>Twinie</span></a>
<nav class="topnav" id="topnav" aria-label="Primary">${l(base + "index.html#product", "Product", "product")}${l(base + "index.html#how", "How it works", "how")}${l(base + "index.html#science", "Science", "science")}${l(base + "docs/index.html", "Documentation", "docs")}${l(base + "docs/mcp/overview.html", "MCP", "mcp")}<a href="https://github.com/mugenkyou/Twinie" rel="noopener" target="_blank">GitHub</a></nav>
<div class="search"><input id="q" type="search" placeholder="Search docs" aria-label="Search documentation" autocomplete="off"><ul id="results" hidden></ul></div>
<a class="cta-sm" href="${base}docs/solution-overview.html">Explore Twinie <span aria-hidden="true">↗</span></a>
<button class="menu" aria-label="Toggle menu" aria-expanded="false" aria-controls="topnav">☰</button></header>`;
}
const head = (title, desc, base, extra = "") => `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(title)}</title><meta name="description" content="${esc(desc)}"><meta name="theme-color" content="#0c0d0b">
<link rel="icon" href="${base}public/favicon/favicon.png"><link rel="stylesheet" href="${base}public/site.css">${extra}</head>`;
const foot = (base) => `<footer><div><b>Twinie</b> · industrial causal intelligence</div><div>All datasets, results and figures shown are from the synthetic factory simulator, not real equipment.</div></footer>
<script src="${base}public/search-index.js"></script><script src="${base}public/site.js"></script>`;

function layout({ slug, title, section, description }, html, toc) {
  const depth = slug.split("/").length - 1;
  const rel = "../".repeat(depth);          // to docs root
  const base = rel + "../";                 // to site root
  const i = pages.findIndex((p) => p.slug === slug);
  const prev = pages[i - 1], next = pages[i + 1];
  const href = (s) => rel + s + ".html";
  const sidebar = nav.map((s) => `<div class="nav-section"><h2>${esc(s.section)}</h2><ul>${s.pages.map(([sl, t]) =>
    `<li><a href="${href(sl)}"${sl === slug ? ' aria-current="page"' : ""}>${esc(t)}</a></li>`).join("")}</ul></div>`).join("");
  const tocHtml = toc.length > 2 ? `<nav class="toc" aria-label="On this page"><h2>On this page</h2><ul>${toc.map((t) =>
    `<li class="d${t.depth}"><a href="#${t.id}">${esc(t.text)}</a></li>`).join("")}</ul></nav>` : "";
  const pn = `<nav class="pn" aria-label="Previous and next">${prev ? `<a class="prev" href="${href(prev.slug)}"><span>Previous</span>${esc(prev.title)}</a>` : "<span></span>"}${next ? `<a class="next" href="${href(next.slug)}"><span>Next</span>${esc(next.title)}</a>` : ""}</nav>`;
  const crumbs = `<nav class="crumbs" aria-label="Breadcrumb"><a href="${href("index")}">Docs</a> / ${esc(section)} / <span>${esc(title)}</span></nav>`;
  return `${head(title + " · Twinie documentation", description || "Twinie documentation", base)}
<body class="docs" data-base="${base}" data-docs="${rel}">${topbar(base, slug.startsWith("mcp/") ? "mcp" : "docs")}
<button class="side-toggle" aria-expanded="false" aria-controls="side">Documentation menu</button>
<div class="shell"><aside class="side" id="side" aria-label="Documentation">${sidebar}</aside>
<main id="main"><article class="${slug === "index" ? "home" : ""}">${slug === "index" ? "" : crumbs}${html}${pn}</article></main>${tocHtml}</div>${foot(base)}</body></html>`;
}

function landing() {
  const tpl = read("landing/index.tpl.html").replace(/\{\{include:([\w-]+)\}\}/g, (_, f) => read(`landing/${f}.html`))
    .replace(/\{\{(\w+)\}\}/g, (m, k) => { if (!(k in vars)) throw new Error(`unknown variable ${m}`); return vars[k]; });
  return `${head("Twinie · Industrial causal intelligence", "Twinie investigates industrial telemetry using causal discovery, competing hypotheses and effect estimation.", "")}
<body class="land" data-base="" data-docs="docs/">${topbar("", "")}${tpl}${foot("")}</body></html>`;
}

if (existsSync(DIST)) rmSync(DIST, { recursive: true });
for (const p of pages) {
  const file = join(ROOT, "docs", p.slug + ".md");
  if (!existsSync(file)) throw new Error(`nav entry without page: ${p.slug}`);
  const [fm, body] = frontMatter(preprocess(readFileSync(file, "utf8")));
  const { html, toc } = renderBody(p.slug, body);
  const out = join(DIST, "docs", p.slug + ".html");
  mkdirSync(dirname(out), { recursive: true });
  writeFileSync(out, layout({ ...p, description: fm.description }, html, toc));
  index.push({ slug: p.slug, title: p.title, section: p.section, text: body.replace(/```[\s\S]*?```/g, " ").replace(/[#*`|>_\[\]()]/g, " ").replace(/\s+/g, " ").slice(0, 6000) });
  if (p.slug !== "index") { // old flat URLs keep working
    const old = join(DIST, p.slug + ".html");
    const to = "../".repeat(p.slug.split("/").length - 1) + "docs/" + p.slug + ".html";
    mkdirSync(dirname(old), { recursive: true });
    writeFileSync(old, `<!doctype html><meta charset="utf-8"><title>Moved</title><meta http-equiv="refresh" content="0; url=${to}"><link rel="canonical" href="${to}"><a href="${to}">This page moved to ${to}</a>`);
  }
}
writeFileSync(join(DIST, "index.html"), landing());
cpSync(join(ROOT, "public"), join(DIST, "public"), { recursive: true });
writeFileSync(join(DIST, "public", "search-index.js"), "window.SEARCH_INDEX=" + JSON.stringify(index) + ";");
console.log(`built ${pages.length} docs pages + landing -> dist/`);

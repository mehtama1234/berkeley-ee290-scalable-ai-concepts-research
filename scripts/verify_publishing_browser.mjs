#!/usr/bin/env node
import fs from "node:fs/promises";
import http from "node:http";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, "..");

const MIME_TYPES = {
  ".html": "text/html; charset=utf-8",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".png": "image/png",
  ".svg": "image/svg+xml",
  ".css": "text/css; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".mjs": "application/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".md": "text/markdown; charset=utf-8",
  ".webp": "image/webp",
  ".ico": "image/x-icon",
};

const VIEWPORTS = [
  { name: "desktop", width: 1440, height: 900 },
  { name: "mobile", width: 390, height: 844 },
];

async function loadPlaywright() {
  const pwEntry = path.resolve(
    REPO_ROOT,
    "app/frontend/node_modules/playwright/index.mjs",
  );
  const mod = await import(pathToFileURL(pwEntry).href);
  return mod.default ?? mod;
}

function startStaticServer(rootDir) {
  return new Promise((resolve, reject) => {
    const server = http.createServer(async (req, res) => {
      try {
        const reqUrl = new URL(req.url || "/", "http://127.0.0.1");
        let pathname = decodeURIComponent(reqUrl.pathname);
        if (pathname.endsWith("/")) {
          pathname += "index.html";
        }
        const safeRel = pathname.replace(/^\/+/, "");
        const filePath = path.resolve(rootDir, safeRel);
        if (!filePath.startsWith(rootDir + path.sep) && filePath !== rootDir) {
          res.writeHead(403, { "Content-Type": "text/plain; charset=utf-8" });
          res.end("Forbidden");
          return;
        }
        const stat = await fs.stat(filePath);
        const finalPath = stat.isDirectory()
          ? path.join(filePath, "index.html")
          : filePath;
        const data = await fs.readFile(finalPath);
        const ext = path.extname(finalPath).toLowerCase();
        const contentType = MIME_TYPES[ext] || "application/octet-stream";
        res.writeHead(200, { "Content-Type": contentType });
        res.end(data);
      } catch (err) {
        if (err && (err.code === "ENOENT" || err.code === "ENOTDIR")) {
          res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
          res.end("Not Found");
        } else {
          res.writeHead(500, { "Content-Type": "text/plain; charset=utf-8" });
          res.end(String(err));
        }
      }
    });
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const addr = server.address();
      resolve({ server, port: addr.port });
    });
  });
}

async function openAndAttachListeners(browser, viewport) {
  const context = await browser.newContext({
    viewport: { width: viewport.width, height: viewport.height },
  });
  const page = await context.newPage();
  const consoleErrors = [];
  const pageErrors = [];
  const failedImageRequests = [];

  page.on("console", (msg) => {
    if (msg.type() === "error") {
      consoleErrors.push(msg.text());
    }
  });
  page.on("pageerror", (err) => {
    pageErrors.push(err.message || String(err));
  });
  page.on("response", (resp) => {
    const req = resp.request();
    const isImage =
      req.resourceType() === "image" ||
      /\.(jpg|jpeg|png|svg|webp)(\?.*)?$/i.test(resp.url());
    if (isImage && resp.status() >= 400) {
      failedImageRequests.push({ url: resp.url(), status: resp.status() });
    }
  });
  page.on("requestfailed", (req) => {
    const isImage =
      req.resourceType() === "image" ||
      /\.(jpg|jpeg|png|svg|webp)(\?.*)?$/i.test(req.url());
    if (isImage) {
      failedImageRequests.push({
        url: req.url(),
        error: req.failure()?.errorText || "requestfailed",
      });
    }
  });

  return { context, page, consoleErrors, pageErrors, failedImageRequests };
}

function check(failures, condition, message) {
  if (!condition) {
    failures.push(message);
  }
  return Boolean(condition);
}

async function verifyWhitepaper(browser, baseUrl, viewport, failures) {
  const { context, page, consoleErrors, pageErrors, failedImageRequests } =
    await openAndAttachListeners(browser, viewport);
  try {
    const url = `${baseUrl}/whitepaper/index.html`;
    const response = await page.goto(url, { waitUntil: "networkidle" });
    const status = response ? response.status() : 0;
    check(
      failures,
      status === 200,
      `Whitepaper (${viewport.name}) HTTP status expected 200, got ${status}`,
    );

    const imgInfo = await page.evaluate(async () => {
      const imgs = Array.from(document.querySelectorAll("img"));
      await Promise.all(
        imgs.map((img) =>
          img.complete
            ? Promise.resolve()
            : new Promise((res) => {
                img.addEventListener("load", res, { once: true });
                img.addEventListener("error", res, { once: true });
              }),
        ),
      );
      return imgs.map((img) => ({
        src: img.getAttribute("src"),
        complete: img.complete,
        naturalWidth: img.naturalWidth,
        naturalHeight: img.naturalHeight,
      }));
    });

    check(
      failures,
      imgInfo.length === 6,
      `Whitepaper (${viewport.name}) expected 6 <img> elements, got ${imgInfo.length}`,
    );
    const decodedCount = imgInfo.filter(
      (img) => img.complete && img.naturalWidth > 0,
    ).length;
    check(
      failures,
      decodedCount === imgInfo.length && imgInfo.length === 6,
      `Whitepaper (${viewport.name}) decoded images ${decodedCount}/${imgInfo.length}`,
    );

    const svgInfo = await page.evaluate(() => {
      const svgs = Array.from(document.querySelectorAll("svg"));
      const nonZero = svgs.filter((svg) => {
        const rect = svg.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
      });
      return { total: svgs.length, nonZero: nonZero.length };
    });
    check(
      failures,
      svgInfo.nonZero >= 6,
      `Whitepaper (${viewport.name}) expected >= 6 non-zero <svg> elements, got ${svgInfo.nonZero}`,
    );

    const overflow = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    }));
    const noOverflow = check(
      failures,
      overflow.scrollWidth <= overflow.innerWidth + 2,
      `Whitepaper (${viewport.name}) horizontal overflow: scrollWidth=${overflow.scrollWidth} > innerWidth=${overflow.innerWidth} + 2`,
    );

    const initialTheme = await page.evaluate(() =>
      document.documentElement.getAttribute("data-theme"),
    );
    await page.click("#themeToggle");
    const afterFirstClick = await page.evaluate(() =>
      document.documentElement.getAttribute("data-theme"),
    );
    await page.click("#themeToggle");
    const afterSecondClick = await page.evaluate(() =>
      document.documentElement.getAttribute("data-theme"),
    );
    const themeToggleOk = check(
      failures,
      afterFirstClick === "dark" && afterSecondClick === initialTheme,
      `Whitepaper (${viewport.name}) theme toggle failed: initial=${initialTheme}, first=${afterFirstClick}, second=${afterSecondClick}`,
    );

    check(
      failures,
      consoleErrors.length === 0,
      `Whitepaper (${viewport.name}) console.error: ${consoleErrors.join("; ")}`,
    );
    check(
      failures,
      pageErrors.length === 0,
      `Whitepaper (${viewport.name}) pageerror: ${pageErrors.join("; ")}`,
    );
    check(
      failures,
      failedImageRequests.length === 0,
      `Whitepaper (${viewport.name}) failed image requests: ${JSON.stringify(failedImageRequests)}`,
    );

    return {
      viewport: `${viewport.width}x${viewport.height}`,
      httpStatus: status,
      imageCount: imgInfo.length,
      decodedImages: decodedCount,
      svgCount: svgInfo.total,
      nonZeroSvgCount: svgInfo.nonZero,
      scrollWidth: overflow.scrollWidth,
      innerWidth: overflow.innerWidth,
      noHorizontalOverflow: noOverflow,
      themeToggleVerified: themeToggleOk,
      consoleErrors: consoleErrors.length,
      pageErrors: pageErrors.length,
      failedImageRequests: failedImageRequests.length,
    };
  } finally {
    await context.close();
  }
}

async function verifySlides(browser, baseUrl, viewport, failures) {
  const { context, page, consoleErrors, pageErrors, failedImageRequests } =
    await openAndAttachListeners(browser, viewport);
  try {
    const url = `${baseUrl}/slides/index.html`;
    const response = await page.goto(url, { waitUntil: "networkidle" });
    const status = response ? response.status() : 0;
    check(
      failures,
      status === 200,
      `Slides (${viewport.name}) HTTP status expected 200, got ${status}`,
    );

    const imgInfo = await page.evaluate(async () => {
      const imgs = Array.from(document.querySelectorAll("img"));
      await Promise.all(
        imgs.map((img) =>
          img.complete
            ? Promise.resolve()
            : new Promise((res) => {
                img.addEventListener("load", res, { once: true });
                img.addEventListener("error", res, { once: true });
              }),
        ),
      );
      return imgs.map((img) => ({
        src: img.getAttribute("src"),
        complete: img.complete,
        naturalWidth: img.naturalWidth,
        naturalHeight: img.naturalHeight,
      }));
    });

    check(
      failures,
      imgInfo.length === 6,
      `Slides (${viewport.name}) expected 6 <img> elements, got ${imgInfo.length}`,
    );
    const decodedCount = imgInfo.filter(
      (img) => img.complete && img.naturalWidth > 0,
    ).length;
    check(
      failures,
      decodedCount === imgInfo.length && imgInfo.length === 6,
      `Slides (${viewport.name}) decoded images ${decodedCount}/${imgInfo.length}`,
    );

    const deckCounts = await page.evaluate(() => ({
      slides: document.querySelectorAll(".slide").length,
      svgs: document.querySelectorAll("svg").length,
    }));
    check(
      failures,
      deckCounts.slides >= 16,
      `Slides (${viewport.name}) expected >= 16 slides, got ${deckCounts.slides}`,
    );
    check(
      failures,
      deckCounts.svgs >= 6,
      `Slides (${viewport.name}) expected >= 6 <svg> elements, got ${deckCounts.svgs}`,
    );

    const overflow = await page.evaluate(() => ({
      scrollWidth: document.documentElement.scrollWidth,
      innerWidth: window.innerWidth,
    }));
    const noOverflow = check(
      failures,
      overflow.scrollWidth <= overflow.innerWidth + 2,
      `Slides (${viewport.name}) horizontal overflow: scrollWidth=${overflow.scrollWidth} > innerWidth=${overflow.innerWidth} + 2`,
    );

    let interactiveChecks = null;
    if (viewport.name === "desktop") {
      // 1. ArrowRight advances slide 1 -> slide 2
      const initialCounter = (await page.textContent("#slideCounter")).trim();
      await page.keyboard.press("ArrowRight");
      const nextCounter = (await page.textContent("#slideCounter")).trim();
      const activeSlideIndex = await page.evaluate(() =>
        Array.from(document.querySelectorAll(".slide")).findIndex((el) =>
          el.classList.contains("active"),
        ),
      );
      const navOk = check(
        failures,
        initialCounter === "01 / 16" &&
          nextCounter === "02 / 16" &&
          activeSlideIndex === 1,
        `Slides ArrowRight navigation failed: ${initialCounter} -> ${nextCounter}, activeIndex=${activeSlideIndex}`,
      );

      // 2. 's' toggles Speaker Notes open and closed cleanly
      await page.keyboard.press("s");
      const notesOpenState = await page.evaluate(() => ({
        bodyClass: document.body.classList.contains("notes-open"),
        ariaPressed: document
          .getElementById("btnNotes")
          ?.getAttribute("aria-pressed"),
        textLength: (
          document.getElementById("notesText")?.textContent || ""
        ).trim().length,
      }));
      await page.keyboard.press("s");
      const notesClosedState = await page.evaluate(() => ({
        bodyClass: document.body.classList.contains("notes-open"),
        ariaPressed: document
          .getElementById("btnNotes")
          ?.getAttribute("aria-pressed"),
      }));
      const notesOk = check(
        failures,
        notesOpenState.bodyClass === true &&
          notesOpenState.ariaPressed === "true" &&
          notesOpenState.textLength > 20 &&
          notesClosedState.bodyClass === false &&
          notesClosedState.ariaPressed === "false",
        `Slides speaker notes toggle failed: open=${JSON.stringify(notesOpenState)}, closed=${JSON.stringify(notesClosedState)}`,
      );

      // 3. 'g' opens Overview Grid showing 16 thumbnails, Escape closes it
      await page.keyboard.press("g");
      const overviewOpenState = await page.evaluate(() => ({
        bodyClass: document.body.classList.contains("overview-open"),
        ariaPressed: document
          .getElementById("btnOverview")
          ?.getAttribute("aria-pressed"),
        cardCount: document.querySelectorAll("#overviewGrid .overview-card")
          .length,
      }));
      await page.keyboard.press("Escape");
      const overviewClosedState = await page.evaluate(() => ({
        bodyClass: document.body.classList.contains("overview-open"),
        ariaPressed: document
          .getElementById("btnOverview")
          ?.getAttribute("aria-pressed"),
      }));
      const overviewOk = check(
        failures,
        overviewOpenState.bodyClass === true &&
          overviewOpenState.ariaPressed === "true" &&
          overviewOpenState.cardCount === 16 &&
          overviewClosedState.bodyClass === false &&
          overviewClosedState.ariaPressed === "false",
        `Slides overview grid toggle failed: open=${JSON.stringify(overviewOpenState)}, closed=${JSON.stringify(overviewClosedState)}`,
      );

      // 4. Theme toggle ('t' and #btnTheme click) switches Light/Dark cleanly
      const themeBefore = await page.evaluate(() =>
        document.documentElement.getAttribute("data-theme"),
      );
      await page.keyboard.press("t");
      const themeAfterKey = await page.evaluate(() =>
        document.documentElement.getAttribute("data-theme"),
      );
      await page.click("#btnTheme");
      const themeAfterBtn = await page.evaluate(() =>
        document.documentElement.getAttribute("data-theme"),
      );
      const themeOk = check(
        failures,
        themeAfterKey !== themeBefore && themeAfterBtn === themeBefore,
        `Slides theme toggle failed: before=${themeBefore}, afterKey=${themeAfterKey}, afterBtn=${themeAfterBtn}`,
      );

      interactiveChecks = {
        arrowRightSlideAdvance: navOk
          ? `${initialCounter} -> ${nextCounter}`
          : false,
        speakerNotesToggle: notesOk,
        overviewGridThumbnails: overviewOpenState.cardCount,
        overviewEscapeClose: overviewOk,
        themeToggle: themeOk
          ? `${themeBefore} -> ${themeAfterKey} -> ${themeAfterBtn}`
          : false,
      };
    }

    check(
      failures,
      consoleErrors.length === 0,
      `Slides (${viewport.name}) console.error: ${consoleErrors.join("; ")}`,
    );
    check(
      failures,
      pageErrors.length === 0,
      `Slides (${viewport.name}) pageerror: ${pageErrors.join("; ")}`,
    );
    check(
      failures,
      failedImageRequests.length === 0,
      `Slides (${viewport.name}) failed image requests: ${JSON.stringify(failedImageRequests)}`,
    );

    return {
      viewport: `${viewport.width}x${viewport.height}`,
      httpStatus: status,
      slideCount: deckCounts.slides,
      imageCount: imgInfo.length,
      decodedImages: decodedCount,
      svgCount: deckCounts.svgs,
      scrollWidth: overflow.scrollWidth,
      innerWidth: overflow.innerWidth,
      noHorizontalOverflow: noOverflow,
      interactiveChecks,
      consoleErrors: consoleErrors.length,
      pageErrors: pageErrors.length,
      failedImageRequests: failedImageRequests.length,
    };
  } finally {
    await context.close();
  }
}

async function main() {
  let server;
  let browser;
  const failures = [];
  try {
    const playwright = await loadPlaywright();
    const started = await startStaticServer(REPO_ROOT);
    server = started.server;
    const baseUrl = `http://127.0.0.1:${started.port}`;

    browser = await playwright.chromium.launch({ headless: true });

    const whitepaperResults = {};
    const slidesResults = {};

    for (const vp of VIEWPORTS) {
      whitepaperResults[vp.name] = await verifyWhitepaper(
        browser,
        baseUrl,
        vp,
        failures,
      );
      slidesResults[vp.name] = await verifySlides(
        browser,
        baseUrl,
        vp,
        failures,
      );
    }

    const ok = failures.length === 0;
    const summary = {
      ok,
      viewports: VIEWPORTS.map((vp) => `${vp.name}:${vp.width}x${vp.height}`),
      image_count: {
        whitepaper: whitepaperResults.desktop.decodedImages,
        slides: slidesResults.desktop.decodedImages,
      },
      svg_count: {
        whitepaper_non_zero: whitepaperResults.desktop.nonZeroSvgCount,
        whitepaper_total: whitepaperResults.desktop.svgCount,
        slides_total: slidesResults.desktop.svgCount,
      },
      checks_passed: {
        whitepaper: whitepaperResults,
        slides: slidesResults,
      },
      failures,
    };

    console.log(JSON.stringify(summary, null, 2));
    if (!ok) {
      process.exitCode = 1;
    }
  } catch (err) {
    console.error(
      JSON.stringify(
        {
          ok: false,
          error: err?.message || String(err),
        },
        null,
        2,
      ),
    );
    process.exitCode = 1;
  } finally {
    if (browser) {
      await browser.close().catch(() => {});
    }
    if (server) {
      await new Promise((res) => server.close(() => res()));
    }
  }
}

await main();

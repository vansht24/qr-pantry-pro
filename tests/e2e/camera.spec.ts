import { expect, type Page } from "@playwright/test";
import { test } from "./retail";

// Supply Chrome with a real video track, leaving ZXing and HTTP lookup intact.
async function camera(page: Page, errors: string[] = []) {
  await page.evaluate((failures) => {
    const canvas = document.createElement("canvas");
    canvas.width = canvas.height = 480;
    const ctx = canvas.getContext("2d")!;
    ctx.fillStyle = "white";
    ctx.fillRect(0, 0, 480, 480);
    const state = { canvas, calls: 0, tracks: [] as MediaStreamTrack[] };
    Object.assign(window, { cameraTest: state });
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: {
        getUserMedia: async (options: MediaStreamConstraints) => {
          state.calls++;
          if (options.audio || !options.video)
            throw new Error("Invalid camera constraints");
          const failure = failures.shift();
          if (failure) throw new DOMException(failure, failure);
          const stream = canvas.captureStream(12);
          state.tracks.push(...stream.getTracks());
          ctx.fillRect(0, 0, 480, 480);
          return stream;
        },
      },
    });
  }, errors);
  await page.getByRole("button", { name: "Scan with camera" }).click();
}

async function tracks(page: Page) {
  return page.evaluate(() =>
    (window as any).cameraTest.tracks.map(
      (t: MediaStreamTrack) => t.readyState,
    ),
  );
}

test.describe("Camera @integrity", () => {
  test("permission, live preview, generated QR, one lookup and one addition", async ({
    shop: p,
  }) => {
    const item = await (
      await p.request.get("/api/products/search/PROD-001")
    ).json();
    const qr = await (
      await p.request.post("/api/products/" + item.id + "/generate-qr")
    ).json();
    await p.goto("/quick-pos");
    let lookups = 0;
    p.on("request", (r) => {
      if (r.url().endsWith("/api/products/search/" + item.id)) lookups++;
    });
    await camera(p);
    const video = p.locator("video");
    await expect(video).toBeVisible();
    await expect
      .poll(() => video.evaluate((v: HTMLVideoElement) => v.videoWidth))
      .toBe(480);
    expect(await tracks(p)).toEqual(["live"]);
    await p.evaluate(async (src) => {
      const image = new Image();
      image.src = src;
      await image.decode();
      const ctx = (window as any).cameraTest.canvas.getContext("2d");
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(image, 0, 0, 480, 480);
    }, qr.qr_code_image);
    await expect(p.getByText("Coffee", { exact: true })).toBeVisible();
    await expect.poll(() => tracks(p)).toEqual(["ended"]);
    await expect(video).toHaveCount(0);
    expect(lookups).toBe(1);
    expect(await p.evaluate(() => (window as any).cameraTest.calls)).toBe(1);
    await expect(p.getByText("Cart (1 items)")).toBeVisible();
    await p.keyboard.press("F2");
    await expect(
      p.getByText("Select a customer", { exact: true }).first(),
    ).toBeVisible();
    await p.locator("#customer").click();
    await p.getByRole("option", { name: "Guest Customer" }).click();
    await p.getByLabel("Guest mobile").fill("9000000001");
    await p.keyboard.press("F2");
    await expect(p.getByText(/Sale Complete/).first()).toBeVisible();
    await expect(p.getByLabel("Guest mobile")).toHaveCount(0);
    const bills = await (await p.request.get("/api/bills")).json();
    expect(bills).toHaveLength(1);
    expect(bills[0].guest_phone).toBe("+919000000001");
    expect(
      (await (await p.request.get("/api/products/search/PROD-001")).json())
        .quantity_in_stock,
    ).toBe(49);
  });

  test("permission denial, missing and busy camera, retry and close", async ({
    shop: p,
  }) => {
    await p.goto("/quick-pos");
    await camera(p, ["NotAllowedError", "NotFoundError", "NotReadableError"]);
    for (const message of [
      /permission denied/,
      /No camera available/,
      /Camera busy/,
    ]) {
      await expect(p.getByRole("dialog")).toContainText(message);
      await p.getByText("Retry camera").click();
    }
    await expect.poll(() => tracks(p)).toEqual(["live"]);
    await p.keyboard.press("Escape");
    await expect.poll(() => tracks(p)).toEqual(["ended"]);
    await p.getByRole("button", { name: "Scan with camera" }).click();
    await expect.poll(() => tracks(p)).toEqual(["ended", "live"]);
    await p.evaluate(() => {
      history.pushState({}, "", "/inventory");
      dispatchEvent(new PopStateEvent("popstate"));
    });
    await expect.poll(() => tracks(p)).toEqual(["ended", "ended"]);
  });

  test("closing during permission prompt releases a late stream", async ({
    shop: p,
  }) => {
    await p.goto("/quick-pos");
    await p.evaluate(() => {
      const state = {
        tracks: [] as MediaStreamTrack[],
        grant: null as null | (() => void),
      };
      Object.assign(window, { cameraTest: state });
      Object.defineProperty(navigator, "mediaDevices", {
        configurable: true,
        value: {
          getUserMedia: () =>
            new Promise((resolve) => {
              state.grant = () => {
                const stream = document.createElement("canvas").captureStream();
                state.tracks.push(...stream.getTracks());
                resolve(stream);
              };
            }),
        },
      });
    });
    await p.getByRole("button", { name: "Scan with camera" }).click();
    await p.waitForFunction(() => !!(window as any).cameraTest.grant);
    await p.keyboard.press("Escape");
    await expect(p.locator("video")).toHaveCount(0);
    await p.evaluate(() => (window as any).cameraTest.grant());
    await expect.poll(() => tracks(p)).toEqual(["ended"]);
    await p.locator("input").first().fill("PROD-001");
    await p.locator("input").first().press("Enter");
    await expect(p.getByText("Cart (1 items)")).toBeVisible();
  });

  test("manual fallback after denial in New Bill", async ({ shop: p }) => {
    await p.goto("/billing/new");
    await camera(p, ["NotAllowedError"]);
    await expect(p.getByRole("dialog")).toContainText("permission denied");
    await p.getByLabel("Manual product code").fill("PROD-002");
    await p.getByText("Use code").click();
    await expect(p.getByText("Tea", { exact: true })).toHaveCount(2);
    await p.locator("#customer").click();
    await p.getByRole("option", { name: "Guest Customer" }).click();
    await p.getByLabel("Guest mobile").fill("9000000001");
    await p.getByRole("button", { name: "Create Bill" }).click();
    await p.waitForURL("**/billing");
    await expect(p.locator("tbody")).toContainText("+919000000001");
  });
});

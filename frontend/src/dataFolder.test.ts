import { expect, it } from "vitest";

import { thisComputer } from "./dataFolder";

it("knows which computer the instructions are for", () => {
    expect(thisComputer("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Chrome/150.0")).toBe(
        "mac",
    );
    expect(thisComputer("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/150.0")).toBe("windows");
    expect(thisComputer("Mozilla/5.0 (X11; Linux x86_64) Firefox/150.0")).toBe("linux");
});

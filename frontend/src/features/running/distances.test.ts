import { describe, expect, it } from "vitest";
import { paceText, parsePace, raceTime } from "../../i18n/format";
import { distanceKeyOf, isRunningEvent, paceOver, parseRaceTime, runningEvent } from "./distances";

describe("running distances", () => {
  it("maps goal events to distances", () => {
    expect(isRunningEvent("run_10k")).toBe(true);
    expect(isRunningEvent("run_ultra")).toBe(false);
    expect(isRunningEvent("1km")).toBe(false);
    expect(distanceKeyOf("run_half")).toBe("half");
    expect(distanceKeyOf("500m")).toBeNull();
    expect(runningEvent("marathon")).toBe("run_marathon");
  });

  it("parses race times", () => {
    expect(parseRaceTime("41:40")).toBe(2500);
    expect(parseRaceTime("1:32:05")).toBe(5525);
    expect(parseRaceTime("40")).toBe(2400);
    expect(parseRaceTime("4:75")).toBeNull();
    expect(parseRaceTime("abc")).toBeNull();
  });

  it("gives the pace of a time over a distance", () => {
    expect(paceOver(10000, 2500)).toBe(250);
  });
});

describe("pace formatting", () => {
  it("formats and parses paces", () => {
    expect(paceText(275)).toBe("4:35");
    expect(paceText(599.6)).toBe("10:00");
    expect(paceText(null)).toBe("—");
    expect(parsePace("4:35")).toBe(275);
    expect(parsePace("4'35")).toBe(275);
    expect(parsePace("4.35 /km")).toBe(275);
    expect(parsePace("275")).toBe(275);
    expect(parsePace("4:75")).toBeNull();
    expect(parsePace("fast")).toBeNull();
  });

  it("formats race times", () => {
    expect(raceTime(2500)).toBe("41:40");
    expect(raceTime(5525)).toBe("1:32:05");
  });
});

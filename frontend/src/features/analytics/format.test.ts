// Run with: node --test src/features/analytics/format.test.ts (Node >= 23 strips types).
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  formatAxis,
  formatCount,
  formatMinutes,
  formatRate,
  formatShare,
  formatStayDays,
  windowLabel,
} from "./format.ts";

test("shares are shown as the API computed them, null as a dash", () => {
  assert.equal(formatShare(0.2331), "23.3%");
  assert.equal(formatShare(1), "100.0%");
  assert.equal(formatShare(null), "—");
  assert.equal(formatShare(undefined), "—");
});

test("counts and rates never invent a value", () => {
  assert.equal(formatCount(86743), "86,743");
  assert.equal(formatCount(0), "0");
  assert.equal(formatCount(null), "—");
  assert.equal(formatRate(16.72), "16.7");
  assert.equal(formatRate(16.72, 2), "16.72");
  assert.equal(formatRate(null), "—");
});

test("durations", () => {
  assert.equal(formatMinutes(null), "—");
  assert.equal(formatMinutes(0.4), "24 s");
  assert.equal(formatMinutes(23), "23 min");
  assert.equal(formatMinutes(100), "1 h 40 min");
  assert.equal(formatMinutes(1500), "1 d 1 h");
  assert.equal(formatStayDays(515.1), "515.1 stay-days");
  assert.equal(formatStayDays(0.5), "12.0 stay-hours");
});

test("window labels distinguish replay horizons from live windows", () => {
  assert.equal(windowLabel("full", true), "Full stay");
  assert.equal(windowLabel("24h", true), "First 24 h");
  assert.equal(windowLabel("24h", false), "Last 24 h");
  assert.equal(windowLabel("7d", false), "Last 7 days");
});

test("axis ticks are compact", () => {
  assert.equal(formatAxis(12000), "12k");
  assert.equal(formatAxis(2500), "2.5k");
  assert.equal(formatAxis(400), "400");
});

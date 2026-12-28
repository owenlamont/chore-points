import { afterEach, expect, test, vi } from "vitest";
import { addMonths, householdToday, periodAround } from "./calendarDates";

afterEach(() => {
	vi.useRealTimers();
});

test.each([
	["2026-01-07T15:59:59Z", "2026-01-07"],
	["2026-01-07T16:00:00Z", "2026-01-08"],
])("takes today's date in UTC+8 at %s", (instant, today) => {
	vi.useFakeTimers({ toFake: ["Date"], now: new Date(instant) });

	expect(householdToday()).toBe(today);
});

test.each([
	["four weeks exactly", "2027-02-10", { start: "2027-02-01", days: 28 }],
	["six weeks", "2026-08-31", { start: "2026-07-27", days: 42 }],
	["across a year end", "2026-12-31", { start: "2026-11-30", days: 35 }],
])("shows whole weeks from Monday for a month of %s", (_, day, period) => {
	expect(periodAround("month", day)).toEqual(period);
});

test("starts a Sunday's week on the Monday before", () => {
	expect(periodAround("week", "2026-03-01")).toEqual({
		start: "2026-02-23",
		days: 7,
	});
});

test.each([
	["2026-01-31", 1, "2026-02-28"],
	["2026-12-15", 1, "2027-01-15"],
	["2026-01-15", -1, "2025-12-15"],
])("moves %s by %i month to %s", (from, months, to) => {
	expect(addMonths(from, months)).toBe(to);
});

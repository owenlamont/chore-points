const HOUSEHOLD_UTC_OFFSET_MS = 8 * 60 * 60 * 1000;
const DAY_MS = 24 * 60 * 60 * 1000;

export type CalendarView = "month" | "week";
export type Period = { start: string; days: number };

function toISODate(epochMs: number): string {
	return new Date(epochMs).toISOString().slice(0, 10);
}

/** Finds the calendar date in UTC+8, wherever the device is. */
export function householdToday(): string {
	return toISODate(Date.now() + HOUSEHOLD_UTC_OFFSET_MS);
}

export function addDays(isoDate: string, days: number): string {
	return toISODate(Date.parse(isoDate) + days * DAY_MS);
}

/** Moves by whole months, stopping at the last day of a shorter month. */
export function addMonths(isoDate: string, months: number): string {
	const date = new Date(isoDate);
	const [year, month] = [date.getUTCFullYear(), date.getUTCMonth() + months];
	const lastDay = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
	return toISODate(Date.UTC(year, month, Math.min(date.getUTCDate(), lastDay)));
}

export function startOfWeek(isoDate: string): string {
	return addDays(isoDate, -((new Date(isoDate).getUTCDay() + 6) % 7));
}

/** Finds the whole Monday-to-Sunday weeks that show a date's week or month. */
export function periodAround(view: CalendarView, isoDate: string): Period {
	if (view === "week") {
		return { start: startOfWeek(isoDate), days: 7 };
	}
	const firstOfMonth = `${isoDate.slice(0, 7)}-01`;
	const start = startOfWeek(firstOfMonth);
	const lastOfMonth = addDays(addMonths(firstOfMonth, 1), -1);
	const end = addDays(startOfWeek(lastOfMonth), 7);
	return { start, days: (Date.parse(end) - Date.parse(start)) / DAY_MS };
}

export function weeksOf({ start, days }: Period): string[][] {
	return Array.from({ length: days / 7 }, (_, week) =>
		Array.from({ length: 7 }, (_, day) => addDays(start, week * 7 + day)),
	);
}

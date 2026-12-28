import type { Claim } from "./api";
import { addDays, type CalendarView, type Period } from "./calendarDates";

const statusLabels = {
	open: "To do",
	submitted: "Waiting for approval",
	approved: "Approved",
	rejected: "Not approved",
	expired: "Expired",
} as const satisfies Record<Claim["status"], string>;

const dayFormat = new Intl.DateTimeFormat(undefined, {
	weekday: "long",
	day: "numeric",
	month: "long",
	timeZone: "UTC",
});

export function formatDay(isoDate: string): string {
	return dayFormat.format(new Date(isoDate));
}

const weekdayFormat = new Intl.DateTimeFormat(undefined, {
	weekday: "short",
	timeZone: "UTC",
});
const monthFormat = new Intl.DateTimeFormat(undefined, {
	month: "long",
	year: "numeric",
	timeZone: "UTC",
});
const weekFormat = new Intl.DateTimeFormat(undefined, {
	day: "numeric",
	month: "short",
	year: "numeric",
	timeZone: "UTC",
});

export function formatWeekday(isoDate: string): string {
	return weekdayFormat.format(new Date(isoDate));
}

export function formatPeriod(
	view: CalendarView,
	day: string,
	{ start, days }: Period,
): string {
	return view === "month"
		? monthFormat.format(new Date(day))
		: weekFormat.formatRange(
				new Date(start),
				new Date(addDays(start, days - 1)),
			);
}

export function formatMoney(cents: number): string {
	return `$${(cents / 100).toFixed(2)}`;
}

export function assignmentLabel(
	{ status, creditedPoints }: Claim,
	settled: boolean,
): string {
	if (status === "approved") {
		return creditedPoints === null
			? "Approved · points pending"
			: `Approved · ${creditedPoints} points`;
	}
	if (status === "open" && settled) return "Closed · not handed in";
	return statusLabels[status];
}

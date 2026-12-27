import type { Chore } from "./api";

export const statusLabels = {
	open: "To do",
	submitted: "Waiting for approval",
	approved: "Approved",
	rejected: "Not approved",
	expired: "Expired",
} as const satisfies Record<Chore["status"], string>;

const dayFormat = new Intl.DateTimeFormat(undefined, {
	weekday: "long",
	day: "numeric",
	month: "long",
	timeZone: "UTC",
});

export function formatDay(isoDate: string): string {
	return dayFormat.format(new Date(isoDate));
}

export function formatMoney(cents: number): string {
	return `$${(cents / 100).toFixed(2)}`;
}

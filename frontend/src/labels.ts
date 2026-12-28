import type { Claim } from "./api";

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

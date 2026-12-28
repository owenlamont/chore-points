import { useEffect, useState } from "react";
import {
	type CalendarView,
	householdToday,
	type Period,
	periodAround,
} from "./calendarDates";

type Loaded<T> = Period & { calendar: T | "failed" };

/**
 * Loads the weeks around the chosen day, and again whenever `chores` changes.
 *
 * `calendar` keeps the last answer for the same weeks while a reload is under way.
 */
export function useCalendar<T>(
	load: (period: Period) => Promise<T>,
	chores: readonly unknown[],
) {
	const [view, setView] = useState<CalendarView>("month");
	const [day, setDay] = useState(householdToday);
	const [loaded, setLoaded] = useState<Loaded<T> | null>(null);
	const { start, days } = periodAround(view, day);

	// biome-ignore lint/correctness/useExhaustiveDependencies: changed chores can change the calendar
	useEffect(() => {
		let current = true;
		const show = (calendar: T | "failed") =>
			current && setLoaded({ start, days, calendar });
		load({ start, days })
			.then(show)
			.catch(() => show("failed"));
		return () => {
			current = false;
		};
	}, [load, start, days, chores]);

	const calendar =
		loaded?.start === start && loaded.days === days
			? loaded.calendar
			: "loading";
	return { view, setView, day, setDay, calendar };
}

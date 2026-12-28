import { type KeyboardEvent, useEffect, useRef } from "react";
import {
	addDays,
	addMonths,
	type CalendarView,
	householdToday,
	periodAround,
	startOfWeek,
	weeksOf,
} from "./calendarDates";
import { formatDay, formatPeriod, formatWeekday } from "./labels";
import { Segmented } from "./Segmented";

const MONTH_ENTRY_LIMIT = 3;

export type CalendarEntry = {
	key: string;
	dueOn: string;
	title: string;
	people: string;
	/** One per assignee: a member's place in the palette, or null outside it. */
	colours: (number | null)[];
	state: "due" | "waiting" | "done" | "expired" | "scheduled";
	status: string;
};

type Props = {
	entries: CalendarEntry[];
	loading: boolean;
	view: CalendarView;
	day: string;
	onView: (view: CalendarView) => void;
	onDay: (day: string) => void;
};

const stateNotes = {
	due: "",
	waiting: "waiting",
	done: "done",
	expired: "expired",
	scheduled: "scheduled",
} as const satisfies Record<CalendarEntry["state"], string>;

function describeDay(
	day: string,
	entries: CalendarEntry[],
	loading: boolean,
): string {
	if (loading) return `${formatDay(day)}; loading`;
	const chores = entries.map(({ title, people, status }) =>
		[title, people, status].filter(Boolean).join(", "),
	);
	return [formatDay(day), ...(chores.length ? chores : ["no chores"])].join(
		"; ",
	);
}

export function Swatch({ colour }: { colour: number | null }) {
	return <span className="swatch" data-colour={colour ?? "none"} aria-hidden />;
}

export function CalendarGrid({
	entries,
	loading,
	view,
	day,
	onView,
	onDay,
}: Props) {
	const chosen = useRef<HTMLButtonElement>(null);
	const movedByKey = useRef(false);
	const today = householdToday();
	const period = periodAround(view, day);
	const entriesByDay = Map.groupBy(entries, ({ dueOn }) => dueOn);
	const turnPage = (pages: number) =>
		view === "month" ? addMonths(day, pages) : addDays(day, pages * 7);

	// biome-ignore lint/correctness/useExhaustiveDependencies: focus follows the chosen day
	useEffect(() => {
		if (movedByKey.current) {
			movedByKey.current = false;
			chosen.current?.focus();
		}
	}, [day]);

	function moveByKey(event: KeyboardEvent) {
		const destinations: Record<string, string> = {
			ArrowLeft: addDays(day, -1),
			ArrowRight: addDays(day, 1),
			ArrowUp: addDays(day, -7),
			ArrowDown: addDays(day, 7),
			Home: startOfWeek(day),
			End: addDays(startOfWeek(day), 6),
			PageUp: turnPage(-1),
			PageDown: turnPage(1),
		};
		const destination = destinations[event.key];
		if (destination === undefined) return;
		event.preventDefault();
		if (destination === day) return;
		movedByKey.current = true;
		onDay(destination);
	}

	return (
		<section className="calendar" aria-labelledby="calendar-heading">
			<div className="calendar-bar">
				<h2 id="calendar-heading" aria-live="polite">
					{formatPeriod(view, day, period)}
				</h2>
				<div className="pager">
					<button
						type="button"
						className="secondary"
						aria-label={`Previous ${view}`}
						onClick={() => onDay(turnPage(-1))}
					>
						‹
					</button>
					<button
						type="button"
						className="secondary"
						onClick={() => onDay(today)}
					>
						Today
					</button>
					<button
						type="button"
						className="secondary"
						aria-label={`Next ${view}`}
						onClick={() => onDay(turnPage(1))}
					>
						›
					</button>
				</div>
				<Segmented
					label="Calendar view"
					options={[
						{ value: "month", text: "Month" },
						{ value: "week", text: "Week" },
					]}
					value={view}
					onChange={onView}
				/>
			</div>
			<table
				// biome-ignore lint/a11y/noNoninteractiveElementToInteractiveRole: the ARIA date grid pattern
				role="grid"
				aria-labelledby="calendar-heading"
				aria-busy={loading}
				data-view={view}
				onKeyDown={moveByKey}
			>
				<thead>
					<tr>
						{weeksOf({ start: period.start, days: 7 })
							.flat()
							.map((weekday) => (
								<th key={weekday} scope="col">
									{formatWeekday(weekday)}
								</th>
							))}
					</tr>
				</thead>
				<tbody>
					{weeksOf(period).map((week) => (
						<tr key={week[0]}>
							{week.map((date) => {
								const due = entriesByDay.get(date) ?? [];
								const limit = view === "month" ? MONTH_ENTRY_LIMIT : due.length;
								return (
									// biome-ignore lint/a11y/useAriaPropsSupportedByRole: a cell in a grid table is a gridcell
									<td key={date} aria-selected={date === day}>
										<button
											type="button"
											ref={date === day ? chosen : null}
											tabIndex={date === day ? 0 : -1}
											aria-label={describeDay(date, due, loading)}
											aria-current={date === today ? "date" : undefined}
											data-outside={
												view === "month" && date.slice(0, 7) !== day.slice(0, 7)
													? true
													: undefined
											}
											onClick={() => onDay(date)}
										>
											<span className="date">{Number(date.slice(8))}</span>
											{due.slice(0, limit).map((entry) => (
												<Block key={entry.key} entry={entry} />
											))}
											{due.length > limit && (
												<span className="more">
													+{due.length - limit}
													<span className="wide-only"> more</span>
												</span>
											)}
										</button>
									</td>
								);
							})}
						</tr>
					))}
				</tbody>
			</table>
		</section>
	);
}

function Block({ entry }: { entry: CalendarEntry }) {
	const { title, people, colours, state } = entry;
	return (
		<span className="entry" data-state={state}>
			<span className="swatches">
				{colours.map((colour, place) => (
					// biome-ignore lint/suspicious/noArrayIndexKey: swatches have no identity of their own
					<Swatch key={place} colour={colour} />
				))}
			</span>
			<strong className="wide-only">{title}</strong>
			<span className="wide-only">
				{[people, stateNotes[state]].filter(Boolean).join(", ")}
			</span>
		</span>
	);
}

import {
	fetchMemberCalendar,
	type MemberChore,
	type MemberScheduledChore,
} from "./api";
import { type CalendarEntry, CalendarGrid } from "./CalendarGrid";
import { assignmentLabel, formatDay } from "./labels";
import { type HandIn, MemberChoreList } from "./MemberChoreList";
import { ScheduledChores } from "./ScheduledChores";
import { useCalendar } from "./useCalendar";

const OWN_COLOUR = 0;

const choreStates = {
	open: "due",
	rejected: "due",
	submitted: "waiting",
	approved: "done",
	expired: "expired",
} as const satisfies Record<MemberChore["status"], CalendarEntry["state"]>;

const withOthers = (coAssigneeNames: string[]) =>
	coAssigneeNames.length > 0 ? `With ${coAssigneeNames.join(", ")}` : "";
const scheduledKey = ({ templateId, dueOn }: MemberScheduledChore) =>
	`${templateId} on ${dueOn}`;

type Props = HandIn & { chores: MemberChore[]; message: string };

export function MemberCalendar({ chores, message, ...handIn }: Props) {
	const { view, setView, day, setDay, calendar } = useCalendar(
		fetchMemberCalendar,
		chores,
	);
	const loaded = typeof calendar === "string" ? null : calendar;
	const created = loaded?.chores ?? [];
	const scheduled = loaded?.scheduled ?? [];
	const entries: CalendarEntry[] = [
		...created.map((chore) => ({
			key: String(chore.id),
			dueOn: chore.dueOn,
			title: chore.title,
			people: withOthers(chore.coAssigneeNames),
			colours: [OWN_COLOUR],
			state: chore.settled ? ("done" as const) : choreStates[chore.status],
			status: assignmentLabel(chore, chore.settled),
		})),
		...scheduled.map((chore) => ({
			key: scheduledKey(chore),
			dueOn: chore.dueOn,
			title: chore.title,
			people: withOthers(chore.coAssigneeNames),
			colours: [OWN_COLOUR],
			state: "scheduled" as const,
			status: "Scheduled",
		})),
	];
	const dueThatDay = created.filter(({ dueOn }) => dueOn === day);
	const scheduledThatDay = scheduled.filter(({ dueOn }) => dueOn === day);

	return (
		<div className="calendar-layout">
			<CalendarGrid
				entries={entries}
				loading={calendar === "loading"}
				view={view}
				day={day}
				onView={setView}
				onDay={setDay}
			/>
			{calendar === "failed" ? (
				<p role="alert">Couldn't load the calendar. Reload the page.</p>
			) : (
				<div className="day-panel">
					<section className="chart" aria-labelledby="day-heading">
						<h2 id="day-heading">{formatDay(day)}</h2>
						<p role="status">{message}</p>
						{calendar === "loading" && <p>Loading chores…</p>}
						{loaded && dueThatDay.length + scheduledThatDay.length === 0 && (
							<p>No chores on {formatDay(day)}.</p>
						)}
						<MemberChoreList chores={dueThatDay} {...handIn} />
					</section>
					<ScheduledChores
						chores={scheduledThatDay.map((chore) => ({
							key: scheduledKey(chore),
							title: chore.title,
							points: chore.points,
							people: withOthers(chore.coAssigneeNames),
						}))}
					/>
				</div>
			)}
		</div>
	);
}

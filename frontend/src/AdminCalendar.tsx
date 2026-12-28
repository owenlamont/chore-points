import { useState } from "react";
import {
	type AdminChore,
	type AdminScheduledChore,
	fetchAdminCalendar,
	type Member,
} from "./api";
import { type CalendarEntry, CalendarGrid, Swatch } from "./CalendarGrid";
import { ChoreChart, type ChoreChartProps } from "./ChoreChart";
import { assignmentLabel, formatDay } from "./labels";
import { ScheduledChores } from "./ScheduledChores";
import { useCalendar } from "./useCalendar";

const PALETTE_SIZE = 6;

const names = (people: Member[]) =>
	people.map(({ displayName }) => displayName).join(", ");
const scheduledKey = ({ templateId, dueOn }: AdminScheduledChore) =>
	`${templateId} on ${dueOn}`;

function choreState({
	assignments,
	settled,
}: AdminChore): CalendarEntry["state"] {
	if (settled) return "done";
	if (assignments.some(({ status }) => status === "submitted")) {
		return "waiting";
	}
	return assignments.every(({ status }) => status === "expired")
		? "expired"
		: "due";
}

export function AdminCalendar({
	chores,
	members,
	...actions
}: Omit<ChoreChartProps, "day">) {
	const { view, setView, day, setDay, calendar } = useCalendar(
		fetchAdminCalendar,
		chores,
	);
	const [chosenIds, setChosenIds] = useState<number[]>([]);
	const memberIds = members.map(({ id }) => id).sort((a, b) => a - b);
	const colourOf = ({ id }: Pick<Member, "id">) =>
		memberIds.includes(id) ? memberIds.indexOf(id) % PALETTE_SIZE : null;
	const isShown = (people: Member[]) =>
		chosenIds.length === 0 || people.some(({ id }) => chosenIds.includes(id));

	const loaded = typeof calendar === "string" ? null : calendar;
	const created = (loaded?.chores ?? []).filter(({ assignments }) =>
		isShown(assignments),
	);
	const scheduled = (loaded?.scheduled ?? []).filter(({ assignees }) =>
		isShown(assignees),
	);
	const entries: CalendarEntry[] = [
		...created.map((chore) => ({
			key: String(chore.id),
			dueOn: chore.dueOn,
			title: chore.title,
			people: names(chore.assignments),
			colours: chore.assignments.map(colourOf),
			state: choreState(chore),
			status: [
				...new Set(
					chore.assignments.map((assignment) =>
						assignmentLabel(assignment, chore.settled),
					),
				),
			].join(", "),
		})),
		...scheduled.map((chore) => ({
			key: scheduledKey(chore),
			dueOn: chore.dueOn,
			title: chore.title,
			people: names(chore.assignees),
			colours: chore.assignees.map(colourOf),
			state: "scheduled" as const,
			status: "Scheduled",
		})),
	];
	const dueThatDay = created.filter(({ dueOn }) => dueOn === day);
	const scheduledThatDay = scheduled.filter(({ dueOn }) => dueOn === day);

	return (
		<div className="calendar-layout">
			<fieldset className="chips">
				<legend>Show chores for</legend>
				<button
					type="button"
					aria-pressed={chosenIds.length === 0}
					onClick={() => setChosenIds([])}
				>
					Everyone
				</button>
				{members.map((member) => {
					const chosen = chosenIds.includes(member.id);
					return (
						<button
							key={member.id}
							type="button"
							aria-pressed={chosen}
							onClick={() =>
								setChosenIds(
									chosen
										? chosenIds.filter((id) => id !== member.id)
										: [...chosenIds, member.id],
								)
							}
						>
							<Swatch colour={colourOf(member)} />
							{member.displayName}
						</button>
					);
				})}
			</fieldset>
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
					<ChoreChart
						key={day}
						day={day}
						chores={dueThatDay}
						members={members}
						{...actions}
					/>
					{calendar === "loading" && <p>Loading chores…</p>}
					{loaded && dueThatDay.length + scheduledThatDay.length === 0 && (
						<p>No chores on {formatDay(day)}.</p>
					)}
					<ScheduledChores
						chores={scheduledThatDay.map((chore) => ({
							key: scheduledKey(chore),
							title: chore.title,
							points: chore.points,
							people: names(chore.assignees),
						}))}
					/>
				</div>
			)}
		</div>
	);
}

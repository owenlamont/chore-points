import { useState } from "react";
import { type Chore, type Member, reassignChore } from "./api";

const dayFormat = new Intl.DateTimeFormat(undefined, {
	weekday: "long",
	day: "numeric",
	month: "long",
	timeZone: "UTC",
});

const statusLabels = {
	open: "To do",
	submitted: "Waiting for approval",
	approved: "Approved",
	rejected: "Not approved",
} as const satisfies Record<Chore["status"], string>;

type Props = {
	chores: Chore[];
	members: Member[];
	onMoved: (chore: Chore) => void;
};

export function ChoreChart({ chores, members, onMoved }: Props) {
	const [message, setMessage] = useState("");
	const nameOf = (memberId: number) =>
		members.find(({ id }) => id === memberId)?.displayName ?? "Someone else";

	function move(chore: Chore, assigneeId: number) {
		reassignChore(chore.id, assigneeId)
			.then((moved) => {
				onMoved(moved);
				setMessage(`Moved “${moved.title}” to ${nameOf(moved.assigneeId)}.`);
			})
			.catch(() =>
				setMessage(
					`Couldn't move “${chore.title}”. Reload to see its latest state.`,
				),
			);
	}

	const days = Map.groupBy(chores, ({ dueOn }) => dueOn);
	return (
		<section className="chart" aria-labelledby="chart-heading">
			<h2 id="chart-heading">Chores</h2>
			<p role="status">{message}</p>
			{chores.length === 0 && (
				<p>Nothing on the chart. Add a chore to start.</p>
			)}
			{[...days].map(([dueOn, due]) => (
				<section key={dueOn} aria-labelledby={`due-${dueOn}`}>
					<h3 id={`due-${dueOn}`}>{dayFormat.format(new Date(dueOn))}</h3>
					<ul>
						{due.map((chore) => (
							<li key={chore.id}>
								<span className="sticker">
									{chore.points}
									<span className="visually-hidden"> points</span>
								</span>
								<div className="chore">
									<strong>{chore.title}</strong>
									<span>
										{statusLabels[chore.status]}
										{chore.templateId !== null && ", repeats"}
									</span>
								</div>
								{chore.status === "open" ? (
									<select
										aria-label={`Who does “${chore.title}”`}
										value={chore.assigneeId}
										onChange={(event) =>
											move(chore, Number(event.currentTarget.value))
										}
									>
										{members.map(({ id, displayName }) => (
											<option key={id} value={id}>
												{displayName}
											</option>
										))}
									</select>
								) : (
									<span>{nameOf(chore.assigneeId)}</span>
								)}
							</li>
						))}
					</ul>
				</section>
			))}
		</section>
	);
}

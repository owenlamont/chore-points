import { useState } from "react";
import {
	approveChore,
	type Chore,
	type Member,
	reassignChore,
	rejectChore,
} from "./api";
import { formatDay, statusLabels } from "./labels";

type Props = {
	chores: Chore[];
	members: Member[];
	onChanged: (chore: Chore) => void;
};

export function ChoreChart({ chores, members, onChanged }: Props) {
	const [message, setMessage] = useState("");
	const [settling, setSettling] = useState(false);
	const nameOf = (memberId: number) =>
		members.find(({ id }) => id === memberId)?.displayName ?? "Someone else";

	function move(chore: Chore, assigneeId: number) {
		reassignChore(chore.id, assigneeId)
			.then((moved) => {
				onChanged(moved);
				setMessage(`Moved “${moved.title}” to ${nameOf(moved.assigneeId)}.`);
			})
			.catch(() =>
				setMessage(
					`Couldn't move “${chore.title}”. Reload to see its latest state.`,
				),
			);
	}

	function settle(chore: Chore, decide: typeof approveChore) {
		setSettling(true);
		decide(chore.id)
			.then((settled) => {
				onChanged(settled);
				setMessage(`${statusLabels[settled.status]}: “${settled.title}”.`);
			})
			.catch(() =>
				setMessage(
					`Couldn't update “${chore.title}”. Reload to see its latest state.`,
				),
			)
			.finally(() => setSettling(false));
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
					<h3 id={`due-${dueOn}`}>{formatDay(dueOn)}</h3>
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
									<div className="decision">
										<span>{nameOf(chore.assigneeId)}</span>
										{chore.status === "submitted" && (
											<>
												<button
													type="button"
													disabled={settling}
													aria-label={`Approve “${chore.title}”`}
													onClick={() => settle(chore, approveChore)}
												>
													Approve
												</button>
												<button
													type="button"
													className="secondary"
													disabled={settling}
													aria-label={`Reject “${chore.title}”`}
													onClick={() => settle(chore, rejectChore)}
												>
													Reject
												</button>
											</>
										)}
									</div>
								)}
							</li>
						))}
					</ul>
				</section>
			))}
		</section>
	);
}

import { type SubmitEvent, useState } from "react";
import { AssigneeFields, readAssignees } from "./AssigneeFields";
import {
	type AdminChore,
	decideClaim,
	type Member,
	reassignChore,
} from "./api";
import { assignmentLabel, formatDay } from "./labels";

type Props = {
	chores: AdminChore[];
	members: Member[];
	onChanged: (chore: AdminChore) => void;
};

export function ChoreChart({ chores, members, onChanged }: Props) {
	const [message, setMessage] = useState("");
	const [saving, setSaving] = useState(false);

	function save(change: Promise<AdminChore>, success: string, failure: string) {
		setSaving(true);
		change
			.then((chore) => {
				onChanged(chore);
				setMessage(success);
			})
			.catch(() => setMessage(failure))
			.finally(() => setSaving(false));
	}

	function move(event: SubmitEvent<HTMLFormElement>, chore: AdminChore) {
		event.preventDefault();
		const ids = readAssignees(new FormData(event.currentTarget));
		if (ids.length === 0) {
			setMessage("Choose at least one assignee.");
			return;
		}
		save(
			reassignChore(chore.id, ids),
			`Saved assignees for “${chore.title}”.`,
			`Couldn't move “${chore.title}”. Reload to see its latest state.`,
		);
	}

	function decide(
		chore: AdminChore,
		member: Member,
		decision: "approve" | "reject",
	) {
		save(
			decideClaim(chore.id, member.id, decision),
			`Saved ${member.displayName}’s claim for “${chore.title}”.`,
			`Couldn't update “${chore.title}”. Reload to see its latest state.`,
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
					<h3 id={`due-${dueOn}`}>{formatDay(dueOn)}</h3>
					<ul>
						{due.map((chore) => (
							<li key={chore.id} className="admin-chore">
								<span className="sticker">
									{chore.points}
									<span className="visually-hidden"> points</span>
								</span>
								<div className="chore">
									<strong>{chore.title}</strong>
									{chore.templateId !== null && <span>Repeats</span>}
								</div>
								<div className="claim-list">
									{chore.assignments.some(
										({ status }) => status === "submitted",
									) &&
										chore.assignments.some(
											({ status }) => status === "open" || status === "expired",
										) && (
											<p>
												Not handed in:{" "}
												{chore.assignments
													.filter(
														({ status }) =>
															status === "open" || status === "expired",
													)
													.map(({ displayName }) => displayName)
													.join(", ")}
												.
											</p>
										)}
									{chore.assignments.map((assignment) => (
										<div className="decision" key={assignment.id}>
											<span>
												<strong>{assignment.displayName}</strong> ·{" "}
												{assignmentLabel(assignment, chore.settled)}
											</span>
											{assignment.status === "submitted" && (
												<>
													<button
														type="button"
														disabled={saving}
														aria-label={`Approve ${assignment.displayName}’s claim for “${chore.title}”`}
														onClick={() => decide(chore, assignment, "approve")}
													>
														Approve
													</button>
													<button
														type="button"
														className="secondary"
														disabled={saving}
														aria-label={`Reject ${assignment.displayName}’s claim for “${chore.title}”`}
														onClick={() => decide(chore, assignment, "reject")}
													>
														Reject
													</button>
												</>
											)}
										</div>
									))}
									{chore.canReassign && (
										<form
											className="reassign"
											onSubmit={(event) => move(event, chore)}
											key={chore.assignments.map(({ id }) => id).join(",")}
										>
											<AssigneeFields
												members={members}
												selected={chore.assignments.map(({ id }) => id)}
												label={`Who does “${chore.title}”`}
											/>
											<button
												type="submit"
												className="secondary"
												disabled={saving}
											>
												Save assignees
											</button>
										</form>
									)}
								</div>
							</li>
						))}
					</ul>
				</section>
			))}
		</section>
	);
}

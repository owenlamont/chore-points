import { type SubmitEvent, useState } from "react";
import { AssigneeFields, readAssignees } from "./AssigneeFields";
import {
	type AdminChore,
	decideClaim,
	deleteChore,
	editChore,
	type Member,
} from "./api";
import { ChoreScopeFields, readChoreScope } from "./ChoreScopeFields";
import { assignmentLabel, formatDay } from "./labels";

export type ChoreChartProps = {
	chores: AdminChore[];
	members: Member[];
	onChanged: (chore: AdminChore) => void;
	onDeleted: (ids: number[]) => void;
	visibleFor?: number;
	/** Heads the chart when every chore is due on this one day. */
	day?: string;
};

export function ChoreChart({
	chores,
	members,
	onChanged,
	onDeleted,
	visibleFor,
	day,
}: ChoreChartProps) {
	const [message, setMessage] = useState("");
	const [saving, setSaving] = useState(false);
	const [editing, setEditing] = useState<number | null>(null);
	const [deleting, setDeleting] = useState<number | null>(null);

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

	function edit(event: SubmitEvent<HTMLFormElement>, chore: AdminChore) {
		event.preventDefault();
		const data = new FormData(event.currentTarget);
		const ids = readAssignees(data);
		if (chore.canReassign && ids.length === 0) {
			setMessage("Choose at least one assignee.");
			return;
		}
		const scope = readChoreScope(data);
		const moved =
			chore.canReassign &&
			(ids.length !== chore.assignments.length ||
				chore.assignments.some(({ id }) => !ids.includes(id)));
		const future = scope === "future";
		if (future && chore.assignmentMode === "rotate" && moved) {
			setMessage(
				"Future turns keep their order. To change who does this one, choose “Only this one”.",
			);
			return;
		}
		const sendAssignees =
			moved ||
			(chore.canReassign && future && chore.assignmentMode === "fixed");
		save(
			editChore(chore.id, {
				title: String(data.get("title")),
				points: Number(data.get("points")),
				dueOn: String(data.get("dueOn")),
				scope,
				...(sendAssignees && { assigneeIds: ids }),
			}).then((saved) => {
				setEditing(null);
				return saved;
			}),
			`Saved “${chore.title}”.`,
			`Couldn't edit “${chore.title}”. Reload to see its latest state.`,
		);
	}

	async function remove(
		event: SubmitEvent<HTMLFormElement>,
		chore: AdminChore,
	) {
		event.preventDefault();
		const scope = readChoreScope(new FormData(event.currentTarget));
		setSaving(true);
		try {
			const { ids } = await deleteChore(chore.id, scope);
			onDeleted(ids);
			setDeleting(null);
			setMessage(`Deleted “${chore.title}”.`);
		} catch {
			setMessage(
				`Couldn't delete “${chore.title}”. Reload to see its latest state.`,
			);
		} finally {
			setSaving(false);
		}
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
	const isVisible = ({ assignments }: AdminChore) =>
		visibleFor === undefined || assignments.some(({ id }) => id === visibleFor);
	return (
		<section className="chart" aria-labelledby="chart-heading">
			<h2 id="chart-heading">{day ? formatDay(day) : "Chores"}</h2>
			<p role="status">{message}</p>
			{!chores.some(isVisible) && !day && (
				<p>
					{visibleFor === undefined
						? "Nothing on the chart. Add a chore to start."
						: "No chores for this person."}
				</p>
			)}
			{[...days].map(([dueOn, due]) => (
				<section
					key={dueOn}
					hidden={!due.some(isVisible)}
					aria-labelledby={day ? "chart-heading" : `due-${dueOn}`}
				>
					{!day && <h3 id={`due-${dueOn}`}>{formatDay(dueOn)}</h3>}
					<ul>
						{due.map((chore) => (
							<li
								key={chore.id}
								className="admin-chore"
								hidden={!isVisible(chore)}
							>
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
									{chore.canEdit && (
										<div>
											<button
												type="button"
												className="secondary"
												aria-label={`Edit “${chore.title}”`}
												aria-expanded={editing === chore.id}
												onClick={() =>
													setEditing(editing === chore.id ? null : chore.id)
												}
											>
												Edit
											</button>
											{editing === chore.id && (
												<form
													className="reassign"
													onSubmit={(event) => edit(event, chore)}
												>
													<label>
														Title
														<input
															name="title"
															required
															maxLength={100}
															defaultValue={chore.title}
														/>
													</label>
													<label>
														Points
														<input
															name="points"
															type="number"
															required
															min={1}
															max={10000}
															defaultValue={chore.points}
														/>
													</label>
													<label>
														Due date
														<input
															name="dueOn"
															type="date"
															required
															defaultValue={chore.dueOn}
														/>
													</label>
													{chore.templateId !== null && <ChoreScopeFields />}
													{chore.canReassign && (
														<AssigneeFields
															members={members}
															selected={chore.assignments.map(({ id }) => id)}
															label={`Who does “${chore.title}”`}
														/>
													)}
													<button
														type="submit"
														className="secondary"
														disabled={saving}
													>
														Save
													</button>
												</form>
											)}
										</div>
									)}
									<button
										type="button"
										className="secondary"
										aria-label={`Delete “${chore.title}”`}
										aria-expanded={deleting === chore.id}
										onClick={() => setDeleting(chore.id)}
									>
										Delete
									</button>
									{deleting === chore.id && (
										<form onSubmit={(event) => void remove(event, chore)}>
											<p>Delete “{chore.title}”? Earned points are kept.</p>
											{chore.assignments.some(
												({ status }) => status === "submitted",
											) && (
												<p>
													Any waiting claims will close without further points.
												</p>
											)}
											{chore.templateId !== null && <ChoreScopeFields />}
											<button type="submit" disabled={saving}>
												Confirm deletion
											</button>
											<button
												type="button"
												className="secondary"
												onClick={() => setDeleting(null)}
											>
												Cancel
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

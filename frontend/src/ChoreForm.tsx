import { type SubmitEvent, useState } from "react";
import { AssigneeFields, readAssignees } from "./AssigneeFields";
import {
	type AdminChore,
	createChore,
	type Member,
	type NewChore,
} from "./api";

function readChore(form: FormData): NewChore {
	const everyDays = Number(form.get("everyDays"));
	return {
		title: String(form.get("title")),
		points: Number(form.get("points")),
		assigneeIds: readAssignees(form),
		dueOn: String(form.get("dueOn")),
		recurrence:
			everyDays === 0
				? null
				: {
						everyDays,
						assignmentMode: form.has("rotate") ? "rotate" : "fixed",
					},
	};
}

function today(): string {
	const now = new Date();
	const month = String(now.getMonth() + 1).padStart(2, "0");
	return `${now.getFullYear()}-${month}-${String(now.getDate()).padStart(2, "0")}`;
}

type Props = { members: Member[]; onCreated: (chore: AdminChore) => void };

export function ChoreForm({ members, onCreated }: Props) {
	const [repeats, setRepeats] = useState(false);
	const [rotates, setRotates] = useState(false);
	const [saving, setSaving] = useState(false);
	const [message, setMessage] = useState("");

	function submit(event: SubmitEvent<HTMLFormElement>) {
		event.preventDefault();
		const form = event.currentTarget;
		const chore = readChore(new FormData(form));
		if (chore.assigneeIds.length === 0) {
			setMessage("Choose at least one assignee.");
			return;
		}
		setSaving(true);
		createChore(chore)
			.then((chore) => {
				onCreated(chore);
				form.reset();
				setRepeats(false);
				setRotates(false);
				setMessage(`Added “${chore.title}”.`);
			})
			.catch(() =>
				setMessage("Couldn't add the chore. Check the details and try again."),
			)
			.finally(() => setSaving(false));
	}

	if (members.length === 0) {
		return <p>Add a member to the household before creating chores.</p>;
	}
	return (
		<form onSubmit={submit}>
			<h2>Add a chore</h2>
			<label>
				What needs doing
				<input name="title" required maxLength={100} pattern=".*\S.*" />
			</label>
			<div className="pair">
				<label>
					Points
					<input name="points" type="number" required min={1} max={10_000} />
				</label>
				<label>
					Due
					<input name="dueOn" type="date" required defaultValue={today()} />
				</label>
			</div>
			<label>
				How often
				<select
					name="everyDays"
					onChange={(event) => {
						const repeats = event.currentTarget.value !== "0";
						setRepeats(repeats);
						if (!repeats) setRotates(false);
					}}
				>
					<option value="0">Just once</option>
					<option value="1">Every day</option>
					<option value="7">Every week</option>
					<option value="14">Every two weeks</option>
				</select>
			</label>
			{repeats && (
				<label className="check">
					<input
						name="rotate"
						type="checkbox"
						checked={rotates}
						onChange={(event) => setRotates(event.currentTarget.checked)}
					/>
					Take turns, starting with this person
				</label>
			)}
			{rotates ? (
				<label>
					Starting member
					<select name="assigneeId">
						{members.map(({ id, displayName }) => (
							<option key={id} value={id}>
								{displayName}
							</option>
						))}
					</select>
				</label>
			) : (
				<AssigneeFields
					members={members}
					selected={members.slice(0, 1).map(({ id }) => id)}
					label="Who does it"
				/>
			)}
			<button type="submit" disabled={saving}>
				Add chore
			</button>
			<p role="status">{message}</p>
		</form>
	);
}

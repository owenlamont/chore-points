import { type SubmitEvent, useState } from "react";
import { type Chore, createChore, type Member, type NewChore } from "./api";

function readChore(form: FormData): NewChore {
	const everyDays = Number(form.get("everyDays"));
	return {
		title: String(form.get("title")),
		points: Number(form.get("points")),
		assigneeId: Number(form.get("assigneeId")),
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

type Props = { members: Member[]; onCreated: (chore: Chore) => void };

export function ChoreForm({ members, onCreated }: Props) {
	const [repeats, setRepeats] = useState(false);
	const [saving, setSaving] = useState(false);
	const [message, setMessage] = useState("");

	function submit(event: SubmitEvent<HTMLFormElement>) {
		event.preventDefault();
		const form = event.currentTarget;
		setSaving(true);
		createChore(readChore(new FormData(form)))
			.then((chore) => {
				onCreated(chore);
				form.reset();
				setRepeats(false);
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
				Who does it
				<select name="assigneeId">
					{members.map(({ id, displayName }) => (
						<option key={id} value={id}>
							{displayName}
						</option>
					))}
				</select>
			</label>
			<label>
				How often
				<select
					name="everyDays"
					onChange={(event) => setRepeats(event.currentTarget.value !== "0")}
				>
					<option value="0">Just once</option>
					<option value="1">Every day</option>
					<option value="7">Every week</option>
					<option value="14">Every two weeks</option>
				</select>
			</label>
			{repeats && (
				<label className="check">
					<input name="rotate" type="checkbox" />
					Take turns, starting with this person
				</label>
			)}
			<button type="submit" disabled={saving}>
				Add chore
			</button>
			<p role="status">{message}</p>
		</form>
	);
}

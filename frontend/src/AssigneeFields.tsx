import type { Member } from "./api";

type Props = { members: Member[]; selected: number[]; label: string };

export function AssigneeFields({ members, selected, label }: Props) {
	return (
		<fieldset className="assignees">
			<legend>{label}</legend>
			{members.map(({ id, displayName }) => (
				<label className="check" key={id}>
					<input
						type="checkbox"
						name="assigneeId"
						value={id}
						defaultChecked={selected.includes(id)}
					/>
					{displayName}
				</label>
			))}
		</fieldset>
	);
}

export function readAssignees(form: FormData): number[] {
	return form.getAll("assigneeId").map(Number);
}

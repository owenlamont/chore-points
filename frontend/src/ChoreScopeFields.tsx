export function ChoreScopeFields() {
	return (
		<label>
			Apply to
			<select name="scope" defaultValue="this">
				<option value="this">Only this one</option>
				<option value="future">This and future ones</option>
			</select>
		</label>
	);
}

export function readChoreScope(form: FormData): "this" | "future" {
	return form.get("scope") === "future" ? "future" : "this";
}

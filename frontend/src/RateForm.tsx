import { type SubmitEvent, useState } from "react";
import { type Settings, updateSettings } from "./api";

type Props = { settings: Settings; onSaved: (settings: Settings) => void };

export function RateForm({ settings, onSaved }: Props) {
	const [message, setMessage] = useState("");

	function submit(event: SubmitEvent<HTMLFormElement>) {
		event.preventDefault();
		const form = new FormData(event.currentTarget);
		updateSettings({ centsPerPoint: Number(form.get("centsPerPoint")) })
			.then((saved) => {
				onSaved(saved);
				setMessage("Rate saved.");
			})
			.catch(() => setMessage("Couldn't save the rate. Try again."));
	}

	return (
		<form onSubmit={submit}>
			<h2>What points are worth</h2>
			<label>
				Cents per point
				<input
					name="centsPerPoint"
					type="number"
					required
					min={1}
					max={10_000}
					defaultValue={settings.centsPerPoint}
				/>
			</label>
			<p>100 points cash in for ${settings.centsPerPoint.toFixed(2)}.</p>
			<button type="submit">Save rate</button>
			<p role="status">{message}</p>
		</form>
	);
}

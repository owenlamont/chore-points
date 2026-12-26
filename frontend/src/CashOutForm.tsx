import { type SubmitEvent, useState } from "react";
import { type Balance, type CashOut, requestCashOut } from "./api";
import { formatMoney } from "./labels";

type Props = { balance: Balance; onRequested: (cashOut: CashOut) => void };

export function CashOutForm({ balance, onRequested }: Props) {
	const { redeemablePoints, centsPerPoint } = balance;
	const [points, setPoints] = useState(String(redeemablePoints));
	const [saving, setSaving] = useState(false);
	const [message, setMessage] = useState("");

	function submit(event: SubmitEvent<HTMLFormElement>) {
		event.preventDefault();
		setSaving(true);
		requestCashOut(Number(points))
			.then((cashOut) => {
				onRequested(cashOut);
				setPoints(String(redeemablePoints - cashOut.points));
				setMessage(
					`Asked for ${formatMoney(cashOut.points * cashOut.centsPerPoint)}.`,
				);
			})
			.catch(() =>
				setMessage("Couldn't ask for that. Reload to see your latest balance."),
			)
			.finally(() => setSaving(false));
	}

	return (
		<form onSubmit={submit}>
			<h2>Cash in points</h2>
			{redeemablePoints === 0 ? (
				<p>No points to cash in right now.</p>
			) : (
				<>
					<label>
						Points to cash in
						<input
							type="number"
							required
							min={1}
							max={redeemablePoints}
							value={points}
							onChange={(event) => setPoints(event.currentTarget.value)}
						/>
					</label>
					<p>Worth {formatMoney(Number(points) * centsPerPoint)}.</p>
					<button type="submit" disabled={saving}>
						Ask for the money
					</button>
				</>
			)}
			<p role="status">{message}</p>
		</form>
	);
}

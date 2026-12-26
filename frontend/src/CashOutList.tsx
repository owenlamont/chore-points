import { useState } from "react";
import { type MemberCashOut, payCashOut } from "./api";
import { formatMoney } from "./labels";

type Props = {
	cashOuts: MemberCashOut[];
	onPaid: (cashOut: MemberCashOut) => void;
};

export function CashOutList({ cashOuts, onPaid }: Props) {
	const [saving, setSaving] = useState(false);
	const [message, setMessage] = useState("");

	function pay({ id, memberName }: MemberCashOut) {
		setSaving(true);
		payCashOut(id)
			.then((paid) => {
				onPaid(paid);
				setMessage(`Marked ${memberName}'s cash-out as paid.`);
			})
			.catch(() =>
				setMessage("Couldn't mark it as paid. Reload to see its latest state."),
			)
			.finally(() => setSaving(false));
	}

	return (
		<section className="cash-outs" aria-labelledby="cash-outs-heading">
			<h2 id="cash-outs-heading">Cash-outs</h2>
			<p role="status">{message}</p>
			{cashOuts.length === 0 && <p>Nobody has asked to cash in points.</p>}
			<ul>
				{cashOuts.map((cashOut) => {
					const { id, memberName, points, centsPerPoint, paid } = cashOut;
					const money = formatMoney(points * centsPerPoint);
					return (
						<li key={id}>
							{memberName}: {points} points for {money}
							{paid ? (
								", paid"
							) : (
								<button
									type="button"
									disabled={saving}
									aria-label={`Mark ${memberName}'s ${money} as paid`}
									onClick={() => pay(cashOut)}
								>
									Mark as paid
								</button>
							)}
						</li>
					);
				})}
			</ul>
		</section>
	);
}

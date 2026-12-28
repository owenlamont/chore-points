import { useEffect, useState } from "react";
import {
	type Balance,
	type CashOut,
	fetchBalance,
	fetchOwnCashOuts,
	fetchOwnChores,
	type MemberChore,
	submitChore,
} from "./api";
import { CashOutForm } from "./CashOutForm";
import { assignmentLabel, formatDay, formatMoney } from "./labels";

type Account = { chores: MemberChore[]; balance: Balance; cashOuts: CashOut[] };

export function MemberScreen() {
	const [account, setAccount] = useState<Account | "loading" | "failed">(
		"loading",
	);

	useEffect(() => {
		let current = true;
		Promise.all([fetchOwnChores(), fetchBalance(), fetchOwnCashOuts()])
			.then(
				([chores, balance, cashOuts]) =>
					current && setAccount({ chores, balance, cashOuts }),
			)
			.catch(() => current && setAccount("failed"));
		return () => {
			current = false;
		};
	}, []);

	if (account === "loading") {
		return <p>Loading your chores…</p>;
	}
	if (account === "failed") {
		return <p role="alert">Couldn't load your chores. Reload the page.</p>;
	}

	return <AccountView loaded={account} />;
}

function AccountView({ loaded }: { loaded: Account }) {
	const [{ chores, balance, cashOuts }, setAccount] = useState(loaded);
	const [saving, setSaving] = useState(false);
	const [message, setMessage] = useState("");
	const update = (change: (latest: Account) => Partial<Account>) =>
		setAccount((latest) => ({ ...latest, ...change(latest) }));

	function handIn(chore: MemberChore) {
		setSaving(true);
		submitChore(chore.id)
			.then((saved) => {
				update((latest) => ({
					chores: latest.chores.map((other) =>
						other.id === saved.id ? saved : other,
					),
				}));
				setMessage(`Handed in “${saved.title}”.`);
			})
			.catch(() =>
				setMessage(
					`Couldn't hand in “${chore.title}”. Reload to see its latest state.`,
				),
			)
			.finally(() => setSaving(false));
	}

	const recordRequest = (cashOut: CashOut) =>
		update((latest) => ({
			cashOuts: [cashOut, ...latest.cashOuts],
			balance: {
				...latest.balance,
				redeemablePoints: latest.balance.redeemablePoints - cashOut.points,
				requestedPoints: latest.balance.requestedPoints + cashOut.points,
			},
		}));

	const isToDo = ({ canSubmit }: MemberChore) => canSubmit;
	const toDo = chores.filter(isToDo);
	const handedIn = chores
		.filter((chore) => !isToDo(chore) && chore.status !== "expired")
		.reverse();

	return (
		<div className="columns">
			<div>
				<section className="chart" aria-labelledby="to-do-heading">
					<h2 id="to-do-heading">Your chores</h2>
					<p role="status">{message}</p>
					{toDo.length === 0 ? (
						<p>All done. Nothing left to hand in.</p>
					) : (
						<ul>
							{toDo.map((chore) => (
								<ChoreRow key={chore.id} chore={chore}>
									<button
										type="button"
										disabled={saving}
										aria-label={`Hand in “${chore.title}”, due ${formatDay(chore.dueOn)}`}
										onClick={() => handIn(chore)}
									>
										{chore.status === "rejected" ? "Hand in again" : "Hand in"}
									</button>
								</ChoreRow>
							))}
						</ul>
					)}
				</section>
				{handedIn.length > 0 && (
					<section className="chart" aria-labelledby="handed-in-heading">
						<h3 id="handed-in-heading">Chore history</h3>
						<ul>
							{handedIn.map((chore) => (
								<ChoreRow key={chore.id} chore={chore} />
							))}
						</ul>
					</section>
				)}
			</div>
			<div className="tools">
				<section className="balance" aria-labelledby="balance-heading">
					<h2 id="balance-heading">Your points</h2>
					<p>
						<strong>{balance.redeemablePoints}</strong> to cash in, worth{" "}
						{formatMoney(balance.redeemablePoints * balance.centsPerPoint)}
					</p>
					{balance.requestedPoints > 0 && (
						<p>{balance.requestedPoints} waiting to be paid</p>
					)}
					<p>{balance.earnedPoints} earned in total</p>
				</section>
				<CashOutForm balance={balance} onRequested={recordRequest} />
				{cashOuts.length > 0 && (
					<section className="cash-outs" aria-labelledby="cash-outs-heading">
						<h2 id="cash-outs-heading">Your cash-outs</h2>
						<ul>
							{cashOuts.map(({ id, points, centsPerPoint, paid }) => (
								<li key={id}>
									{points} points for {formatMoney(points * centsPerPoint)},{" "}
									{paid ? "paid" : "not paid yet"}
								</li>
							))}
						</ul>
					</section>
				)}
			</div>
		</div>
	);
}

type RowProps = { chore: MemberChore; children?: React.ReactNode };

function ChoreRow({ chore, children }: RowProps) {
	return (
		<li>
			<span className="sticker">
				{chore.creditedPoints ?? chore.points}
				<span className="visually-hidden"> points</span>
			</span>
			<div className="chore">
				<strong>{chore.title}</strong>
				{chore.coAssigneeNames.length > 0 && (
					<span>With {chore.coAssigneeNames.join(", ")}</span>
				)}
				<span>
					{formatDay(chore.dueOn)}
					{(chore.status !== "open" || chore.settled) &&
						`, ${assignmentLabel(chore, chore.settled)}`}
				</span>
			</div>
			{children}
		</li>
	);
}

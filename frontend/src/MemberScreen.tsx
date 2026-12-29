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
import { compareListedChores } from "./choreOrder";
import { formatMoney } from "./labels";
import { MemberCalendar } from "./MemberCalendar";
import { MemberChoreList } from "./MemberChoreList";
import { type ScreenView, ScreenViewSwitch } from "./Segmented";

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
	const [view, setView] = useState<ScreenView>("list");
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

	const handInProps = { saving, onHandIn: handIn };
	const isToDo = ({ canSubmit }: MemberChore) => canSubmit;
	const toDo = chores.filter(isToDo).sort(compareListedChores);
	const handedIn = chores
		.filter((chore) => !isToDo(chore) && chore.status !== "expired")
		.reverse();

	return (
		<div className="columns" data-view={view}>
			<ScreenViewSwitch value={view} onChange={setView} />
			{view === "calendar" ? (
				<MemberCalendar chores={chores} message={message} {...handInProps} />
			) : (
				<div>
					<section className="chart" aria-labelledby="to-do-heading">
						<h2 id="to-do-heading">Your chores</h2>
						<p role="status">{message}</p>
						{toDo.length === 0 ? (
							<p>All done. Nothing left to hand in.</p>
						) : (
							<MemberChoreList chores={toDo} {...handInProps} />
						)}
					</section>
					{handedIn.length > 0 && (
						<section className="chart" aria-labelledby="handed-in-heading">
							<h3 id="handed-in-heading">Chore history</h3>
							<MemberChoreList chores={handedIn} {...handInProps} />
						</section>
					)}
				</div>
			)}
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

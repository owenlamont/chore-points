import { useEffect, useState } from "react";
import { AdminCalendar } from "./AdminCalendar";
import {
	type AdminChore,
	fetchCashOuts,
	fetchChores,
	fetchMembers,
	fetchSettings,
	type Member,
	type MemberCashOut,
	type Settings,
} from "./api";
import { CashOutList } from "./CashOutList";
import { ChoreChart } from "./ChoreChart";
import { ChoreForm } from "./ChoreForm";
import { McpTokenControls } from "./McpTokenControls";
import { RateForm } from "./RateForm";
import { type ScreenView, ScreenViewSwitch } from "./Segmented";

type Household = {
	members: Member[];
	chores: AdminChore[];
	settings: Settings;
	cashOuts: MemberCashOut[];
};

function byDueDate(first: AdminChore, second: AdminChore): number {
	return first.dueOn.localeCompare(second.dueOn) || first.id - second.id;
}

export function AdminScreen() {
	const [household, setHousehold] = useState<Household | "loading" | "failed">(
		"loading",
	);

	const [showTokens, setShowTokens] = useState(false);
	const [view, setView] = useState<ScreenView>("list");

	useEffect(() => {
		let current = true;
		Promise.all([
			fetchMembers(),
			fetchChores(),
			fetchSettings(),
			fetchCashOuts(),
		])
			.then(
				([members, chores, settings, cashOuts]) =>
					current && setHousehold({ members, chores, settings, cashOuts }),
			)
			.catch(() => current && setHousehold("failed"));
		return () => {
			current = false;
		};
	}, []);

	if (household === "loading") {
		return <p>Loading chores…</p>;
	}
	if (household === "failed") {
		return <p role="alert">Couldn't load the chores. Reload the page.</p>;
	}

	const { members, chores, settings, cashOuts } = household;
	const update = (change: (latest: Household) => Partial<Household>) =>
		setHousehold((latest) =>
			typeof latest === "string" ? latest : { ...latest, ...change(latest) },
		);
	const saveChore = (saved: AdminChore) =>
		update((latest) => ({
			chores: [
				...latest.chores.filter(({ id }) => id !== saved.id),
				saved,
			].sort(byDueDate),
		}));

	const Chores = view === "calendar" ? AdminCalendar : ChoreChart;

	return (
		<div className="columns" data-view={view}>
			<ScreenViewSwitch value={view} onChange={setView} />
			<Chores
				chores={chores}
				members={members}
				onChanged={saveChore}
				onDeleted={(ids) =>
					update((latest) => ({
						chores: latest.chores.filter(({ id }) => !ids.includes(id)),
					}))
				}
			/>
			<div className="tools">
				<CashOutList
					cashOuts={cashOuts}
					onPaid={(paid) =>
						update((latest) => ({
							cashOuts: latest.cashOuts.map((other) =>
								other.id === paid.id ? paid : other,
							),
						}))
					}
				/>
				<ChoreForm members={members} onCreated={saveChore} />
				<RateForm
					settings={settings}
					onSaved={(saved) => update(() => ({ settings: saved }))}
				/>
				<section className="agent-access">
					<h2>Agent access</h2>
					<button
						type="button"
						className="secondary"
						aria-expanded={showTokens}
						onClick={() => setShowTokens(!showTokens)}
					>
						{showTokens ? "Hide access tokens" : "Manage access tokens"}
					</button>
					{showTokens && <McpTokenControls />}
				</section>
			</div>
		</div>
	);
}

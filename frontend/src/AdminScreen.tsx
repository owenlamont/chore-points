import { useEffect, useState } from "react";
import {
	type Chore,
	fetchChores,
	fetchMembers,
	fetchSettings,
	type Member,
	type Settings,
} from "./api";
import { ChoreChart } from "./ChoreChart";
import { ChoreForm } from "./ChoreForm";
import { RateForm } from "./RateForm";

type Household = { members: Member[]; chores: Chore[]; settings: Settings };

function byDueDate(first: Chore, second: Chore): number {
	return first.dueOn.localeCompare(second.dueOn) || first.id - second.id;
}

export function AdminScreen() {
	const [household, setHousehold] = useState<Household | "loading" | "failed">(
		"loading",
	);

	useEffect(() => {
		let current = true;
		Promise.all([fetchMembers(), fetchChores(), fetchSettings()])
			.then(
				([members, chores, settings]) =>
					current && setHousehold({ members, chores, settings }),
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

	const { members, chores, settings } = household;
	const update = (change: (latest: Household) => Partial<Household>) =>
		setHousehold((latest) =>
			typeof latest === "string" ? latest : { ...latest, ...change(latest) },
		);
	const saveChore = (saved: Chore) =>
		update((latest) => ({
			chores: [
				...latest.chores.filter(({ id }) => id !== saved.id),
				saved,
			].sort(byDueDate),
		}));

	return (
		<div className="admin">
			<ChoreChart chores={chores} members={members} onMoved={saveChore} />
			<div className="tools">
				<ChoreForm members={members} onCreated={saveChore} />
				<RateForm
					settings={settings}
					onSaved={(saved) => update(() => ({ settings: saved }))}
				/>
			</div>
		</div>
	);
}

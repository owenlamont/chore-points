import type { AdminChore } from "./api";

type ListedChore = Pick<AdminChore, "dueOn" | "title">;

const titles = new Intl.Collator(undefined, { numeric: true });

export function compareListedChores(first: ListedChore, second: ListedChore) {
	return (
		first.dueOn.localeCompare(second.dueOn) ||
		titles.compare(first.title, second.title)
	);
}

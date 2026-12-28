import type { MemberChore } from "./api";
import { assignmentLabel, formatDay } from "./labels";

export type HandIn = {
	saving: boolean;
	onHandIn: (chore: MemberChore) => void;
};

export function MemberChoreList({
	chores,
	saving,
	onHandIn,
}: HandIn & { chores: MemberChore[] }) {
	return (
		<ul>
			{chores.map((chore) => (
				<li key={chore.id}>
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
					{chore.canSubmit && (
						<button
							type="button"
							disabled={saving}
							aria-label={`Hand in “${chore.title}”, due ${formatDay(chore.dueOn)}`}
							onClick={() => onHandIn(chore)}
						>
							{chore.status === "rejected" ? "Hand in again" : "Hand in"}
						</button>
					)}
				</li>
			))}
		</ul>
	);
}

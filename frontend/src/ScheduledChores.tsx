type Props = {
	chores: { key: string; title: string; points: number; people: string }[];
};

export function ScheduledChores({ chores }: Props) {
	if (chores.length === 0) return null;
	return (
		<section className="chart" aria-labelledby="scheduled-heading">
			<h3 id="scheduled-heading">Scheduled, not open yet</h3>
			<ul>
				{chores.map(({ key, title, points, people }) => (
					<li key={key}>
						<span className="sticker">
							{points}
							<span className="visually-hidden"> points</span>
						</span>
						<div className="chore">
							<strong>{title}</strong>
							{people && <span>{people}</span>}
						</div>
					</li>
				))}
			</ul>
		</section>
	);
}

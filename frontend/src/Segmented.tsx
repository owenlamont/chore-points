type Props<T extends string> = {
	label: string;
	options: readonly { value: T; text: string }[];
	value: T;
	onChange: (value: T) => void;
};

export function Segmented<T extends string>({
	label,
	options,
	value,
	onChange,
}: Props<T>) {
	return (
		<fieldset className="segmented">
			<legend className="visually-hidden">{label}</legend>
			{options.map((option) => (
				<button
					key={option.value}
					type="button"
					aria-pressed={option.value === value}
					onClick={() => onChange(option.value)}
				>
					{option.text}
				</button>
			))}
		</fieldset>
	);
}

export type ScreenView = "list" | "calendar";

type ScreenViewProps = Pick<Props<ScreenView>, "value" | "onChange">;

export function ScreenViewSwitch(props: ScreenViewProps) {
	return (
		<Segmented
			label="Show chores as"
			options={[
				{ value: "list", text: "List" },
				{ value: "calendar", text: "Calendar" },
			]}
			{...props}
		/>
	);
}

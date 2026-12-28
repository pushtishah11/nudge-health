// One medicine, day by day: a dot on the top row on a day the person said
// they took it, and a ring on the bottom row on a day they said they didn't.
// A day can have both. Blank means it wasn't mentioned, which isn't "not
// taken": only a ring says that. No count of days taken, since that would
// read as a score.
import type { MedicineTrend, TrendDay } from "../api/trends";
import { dayName } from "../dates";
import { medicineName } from "../draftText";
import { DayChart } from "./DayChart";
import { DayList } from "./DayList";
import { Dot } from "./Dot";
import { NO_CHECK_IN } from "./words";

const ROW = 18;
const HEIGHT = ROW * 2;
const TAKEN_Y = ROW * 0.5;
const NOT_TAKEN_Y = ROW * 1.5;
const LEVELS = [
  { y: TAKEN_Y, label: "taken" },
  { y: NOT_TAKEN_Y, label: "not taken" },
];

type DoseDay = MedicineTrend["days"][number];

// "taken", "2 taken", "taken, not taken": how many when more than one.
const times = (n: number, said: string) => (n > 1 ? `${n} ${said}` : said);

function said(day: DoseDay): string[] {
  return [
    ...(day.taken ? [times(day.taken, "taken")] : []),
    ...(day.not_taken ? [times(day.not_taken, "not taken")] : []),
  ];
}

export function MedicineChart({ medicine, days }: { medicine: MedicineTrend; days: TrendDay[] }) {
  const name = medicineName(medicine);
  const state = (day: DoseDay, index: number) => {
    if (!days[index]!.checked_in) return NO_CHECK_IN;
    return said(day).join(", ") || "not mentioned";
  };
  return (
    <section aria-label={name} className="trend">
      <h3>{name}</h3>
      <DayChart
        dates={medicine.days.map((day) => day.log_date)}
        height={HEIGHT}
        label={`${name}, day by day`}
        levels={LEVELS}
        mark={(column) => {
          const day = medicine.days[column.index]!;
          const when = `${dayName(day.log_date)}: ${name}`;
          return (
            <>
              {day.taken > 0 && <Dot column={column} y={TAKEN_Y} title={`${when}, ${times(day.taken, "taken")}`} />}
              {day.not_taken > 0 && (
                <Dot ring column={column} y={NOT_TAKEN_Y} title={`${when}, ${times(day.not_taken, "not taken")}`} />
              )}
            </>
          );
        }}
      />
      <DayList items={medicine.days.map((day, index) => `${dayName(day.log_date)}: ${state(day, index)}`)} />
    </section>
  );
}

/**
 * PLACEHOLDER calculation rules — example values for the UI only.
 * None of these come from Law 14/2025; the real rules are not built yet.
 */
export const PLACEHOLDER_RULES = {
  placeholder: true,
  /** Days used to turn a monthly wage into a daily wage. */
  daysPerMonth: 30,
  /** Hours used to turn a monthly wage into an hourly wage. */
  hoursPerMonth: 208,
  /** Months of wage paid per year of service on termination. */
  compensationMonthsPerYear: 2,
  /** Months of wage paid in lieu of notice when none was given. */
  noticeMonths: 2,
  /** Yearly leave balance, and the larger balance after `longServiceYears`. */
  leaveDays: 21,
  leaveDaysLongService: 30,
  longServiceYears: 10,
  /** Overtime multipliers on the hourly wage. */
  dayOvertimeRate: 1.35,
  nightOvertimeRate: 1.7,
  restDayRate: 2,
} as const;

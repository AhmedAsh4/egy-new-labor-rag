/**
 * Law 14/2025 calculators: a TypeScript port of src/calculators/*.py.
 *
 * Same rules, same article citations, same labelled assumptions. Every
 * function mirrors its Python twin step for step; __tests__/parity.test.ts
 * replays tests/data/calc_cases.json (recorded from Python) and checks the
 * amounts, step amounts, articles, open questions and extra values match.
 */

import { dec, Dec, money } from "./decimal";
import { nAr, nEn, oq, result, step, type CalcResult, type OpenQuestion, type Step } from "./common";

type N = Dec | string | number;

// --- end of service (end_of_service.py) ---------------------------------------

export type EndCase = "fixed_term_employer" | "unlawful_dismissal" | "economic" | "after_sixty";

export interface EndOfServiceInput {
  monthly_wage: N;
  service_years: N;
  case: EndCase;
  has_insurance_rights?: boolean | null;
  service_months?: N;
}

export function endOfService(i: EndOfServiceInput): CalcResult {
  const wage = dec(i.monthly_wage, "monthly_wage");
  let years = dec(i.service_years, "service_years").plus(dec(i.service_months ?? 0, "service_months").div(12));
  let common: OpenQuestion[] = oq("wage-basis");
  const proRata: Step[] = [];
  if (!years.isInteger()) {
    common = [...oq("partial-years"), ...common];
    years = years.round(2);
    proRata.push(
      step(`Partial year counted pro rata (assumption): ${nEn(years)} years of service`, `كسر السنة محسوب بنسبته (افتراض): ${nAr(years)} سنة خدمة`),
    );
  }
  const W = { en: nEn(wage), ar: nAr(wage) };
  const Y = { en: nEn(years), ar: nAr(years) };

  if (i.case === "fixed_term_employer") {
    const amount = money(wage.times(years));
    return result(
      amount,
      [
        ...proRata,
        step(
          `Employer ended a fixed-term contract: one month's wage per year of service = ${W.en} × ${Y.en}`,
          `إنهاء صاحب العمل لعقد محدد المدة: أجر شهر عن كل سنة خدمة = ${W.ar} × ${Y.ar}`,
          ["154"],
          amount,
        ),
      ],
      [...oq("art154-scope"), ...common],
    );
  }

  if (i.case === "unlawful_dismissal") {
    const amount = money(wage.times(2).times(years));
    return result(
      amount,
      [
        ...proRata,
        step(
          `Unlawful dismissal: at least two months' wage per year of service = ${W.en} × 2 × ${Y.en}`,
          `إنهاء بسبب غير مشروع: تعويض لا يقل عن أجر شهرين عن كل سنة خدمة = ${W.ar} × ٢ × ${Y.ar}`,
          ["165"],
          amount,
        ),
        step(
          "The court sets the actual compensation; this is the floor. Other legal rights are kept.",
          "المحكمة بتحدد التعويض الفعلي، وده الحد الأدنى. ولا يخل ذلك بباقي حقوق العامل.",
          ["165"],
        ),
      ],
      [...oq("art165-minimum"), ...common],
      [],
      {},
      true,
    );
  }

  if (i.case === "economic") {
    const first = Dec.min(years, Dec.of(5));
    const later = Dec.max(years.minus(5), Dec.ZERO);
    const a1 = money(wage.times(first));
    const a2 = money(wage.times("1.5").times(later));
    return result(
      money(wage.times(first).plus(wage.times("1.5").times(later))),
      [
        ...proRata,
        step(`First five years: one month's wage per year = ${W.en} × ${nEn(first)}`, `أول خمس سنين: أجر شهر عن كل سنة = ${W.ar} × ${nAr(first)}`, ["241"], a1),
        step(
          `Years after the fifth: one and a half months' wage per year = ${W.en} × 1.5 × ${nEn(later)}`,
          `ما زاد على خمس سنين: أجر شهر ونص عن كل سنة = ${W.ar} × ١٫٥ × ${nAr(later)}`,
          ["241"],
          a2,
        ),
      ],
      [...oq("art241-scope"), ...common],
    );
  }

  if (i.case === "after_sixty") {
    if (i.has_insurance_rights == null) throw new RangeError("after_sixty needs has_insurance_rights (art. 172)");
    if (i.has_insurance_rights) {
      return result(
        money(Dec.ZERO),
        [
          step(
            "Social insurance covers the period after 60, so art. 172 grants no award.",
            "التأمينات الاجتماعية بتغطي المدة بعد الستين، فمفيش مكافأة المادة ١٧٢.",
            ["172"],
            money(Dec.ZERO),
          ),
        ],
        oq("art172-insurance"),
      );
    }
    const first = Dec.min(years, Dec.of(5));
    const later = Dec.max(years.minus(5), Dec.ZERO);
    return result(
      money(wage.times("0.5").times(first).plus(wage.times(later))),
      [
        ...proRata,
        step(
          `First five years after 60: half a month's last wage per year = ${W.en} × 0.5 × ${nEn(first)}`,
          `أول خمس سنين بعد الستين: أجر نص شهر عن كل سنة = ${W.ar} × ٠٫٥ × ${nAr(first)}`,
          ["172"],
          money(wage.times("0.5").times(first)),
        ),
        step(`Later years: one month's last wage per year = ${W.en} × ${nEn(later)}`, `السنين اللي بعد كده: أجر شهر عن كل سنة = ${W.ar} × ${nAr(later)}`, ["172"], money(wage.times(later))),
      ],
      [...oq("art172-insurance"), ...common],
      [{ en: "Art. 172 bases the award on the last wage received.", ar: "المادة ١٧٢ بتحسب المكافأة على آخر أجر." }],
    );
  }

  throw new RangeError(`Unknown case ${String(i.case)}`);
}

// --- notice (notice.py) -------------------------------------------------------

const STATUTORY_NOTICE_MONTHS = Dec.of(3); // art. 156

export interface NoticeInput {
  monthly_wage: N;
  ended_by: "employer" | "worker";
  notice_served_months?: N;
  agreed_notice_months?: N;
  employer_waived?: boolean;
}

export function notice(i: NoticeInput): CalcResult {
  const wage = dec(i.monthly_wage, "monthly_wage");
  const served = dec(i.notice_served_months ?? 0, "notice_served_months");
  const period = dec(i.agreed_notice_months ?? STATUTORY_NOTICE_MONTHS, "agreed_notice_months");
  if (period.lt(STATUTORY_NOTICE_MONTHS)) throw new RangeError("Notice cannot be agreed below three months (art. 161)");

  const steps: Step[] = [
    step(
      `Notice for an open-ended contract: ${nEn(period)} months, in writing`,
      `مهلة الإخطار في العقد غير محدد المدة: ${nAr(period)} شهور، كتابة`,
      period.gt(STATUTORY_NOTICE_MONTHS) ? ["156", "161"] : ["156"],
    ),
  ];
  const unserved = Dec.max(period.minus(served), Dec.ZERO);
  const extra: CalcResult["extra"] = { notice_months: period, unserved_months: unserved };

  if (i.ended_by === "employer") {
    const amount = money(wage.times(unserved));
    steps.push(
      step(
        `Employer ended the contract with ${nEn(unserved)} months of notice unserved: wage for that part = ${nEn(wage)} × ${nEn(unserved)}`,
        `صاحب العمل أنهى العقد قبل انقضاء المهلة بـ ${nAr(unserved)} شهر: أجر الجزء الباقي = ${nAr(wage)} × ${nAr(unserved)}`,
        ["164"],
        amount,
      ),
    );
    const notes = unserved.isZero()
      ? []
      : [
          {
            en: "The unserved notice counts as service, and the employer keeps its obligations for it (art. 164 para. 2).",
            ar: "المدة الباقية من المهلة بتتحسب من مدة الخدمة، وصاحب العمل بيفضل ملتزم بأعبائها (مادة ١٦٤ فقرة ٢).",
          },
        ];
    return result(amount, steps, oq("notice-partial", "wage-basis"), notes, extra);
  }

  if (i.ended_by === "worker") {
    steps.push(
      step(
        "Worker ended the contract: no pay in lieu of notice is owed to the worker. If they left early, the contract ends when they stop work.",
        "العامل هو اللي أنهى العقد: مالوش بدل مهلة إخطار، ولو ساب الشغل قبل انقضاء المهلة العقد بينتهي من وقت تركه العمل.",
        ["164"],
        money(Dec.ZERO),
      ),
    );
    const notes = [{ en: "The employer may waive all or part of the worker's notice (art. 161 para. 2).", ar: "صاحب العمل يقدر يعفي العامل من المهلة كلها أو جزء منها (مادة ١٦١ فقرة ٢)." }];
    let open: OpenQuestion[] = [];
    let owed = money(Dec.ZERO);
    if (!unserved.isZero() && i.employer_waived) {
      steps.push(
        step(
          "The employer waived the notice, so the worker owes nothing for leaving early.",
          "صاحب العمل أعفى العامل من مهلة الإخطار، فالعامل مش ملتزم بحاجة عن مشيه بدري.",
          ["161"],
          money(Dec.ZERO),
        ),
      );
    } else if (!unserved.isZero()) {
      owed = money(wage.times(unserved));
      open = oq("worker-short-notice", "wage-basis");
      steps.push(
        step(
          `Assumption: the worker may owe the employer their wage for the unserved notice = ${nEn(wage)} × ${nEn(unserved)} = ${nEn(owed)}`,
          `افتراض: ممكن العامل يلتزم لصاحب العمل بأجره عن الجزء الباقي من المهلة = ${nAr(wage)} × ${nAr(unserved)} = ${nAr(owed)}`,
          ["161", "164"],
          owed,
        ),
      );
    }
    return result(money(Dec.ZERO), steps, open, notes, { ...extra, owed_by_worker: owed });
  }

  throw new RangeError(`ended_by must be 'employer' or 'worker', got ${String(i.ended_by)}`);
}

// --- annual leave (annual_leave.py) -------------------------------------------

export interface AnnualLeaveInput {
  service_years: N;
  age: N;
  days_taken?: N;
  years_all_employers?: N | null;
  disability?: boolean;
  hazardous_or_remote?: boolean;
  daily_wage?: N | null;
  refused_leave_in_writing?: boolean;
}

export function annualLeave(i: AnnualLeaveInput): CalcResult {
  const service = dec(i.service_years, "service_years");
  const age = dec(i.age, "age");
  const taken = dec(i.days_taken ?? 0, "days_taken");
  const allYears = i.years_all_employers != null ? dec(i.years_all_employers, "years_all_employers") : service;
  let questions: OpenQuestion[] = [];
  const steps: Step[] = [
    step(
      "Leave days do not include public holidays, official occasions or weekly rest days.",
      "أيام الأعياد والمناسبات الرسمية والراحة الأسبوعية ما بتدخلش في حساب الإجازة.",
      ["124"],
    ),
  ];

  if (service.lt("0.5")) {
    steps.push(step("Less than six months of service: no annual leave yet.", "مدة الخدمة أقل من ٦ شهور: لسه مفيش إجازة سنوية.", ["124"]));
    return result(money(Dec.ZERO), steps, [], [], { entitlement_days: Dec.ZERO, remaining_days: Dec.ZERO });
  }

  let base: Dec;
  let why: { en: string; ar: string };
  if (service.lt(1)) {
    const months = service.times(12);
    base = Dec.of(15).times(months).div(12).round(2);
    why = { en: `under one year: 15 × ${nEn(months)} months ÷ 12 (assumption)`, ar: `أقل من سنة: ١٥ × ${nAr(months)} شهر ÷ ١٢ (افتراض)` };
    questions = [...questions, ...oq("leave-first-year")];
  } else if (i.disability) {
    base = Dec.of(45);
    why = { en: "person with a disability or of short stature", ar: "من الأشخاص ذوي الإعاقة والأقزام" };
  } else if (allYears.gte(10) || age.gt(50)) {
    base = Dec.of(30);
    why = { en: "ten full years of service or age over fifty", ar: "عشر سنين خدمة كاملة أو السن فوق خمسين" };
    questions = [...questions, ...oq("leave-50")];
  } else {
    base = Dec.of(21);
    why = { en: "from the second year of service", ar: "اعتبارًا من السنة التانية" };
  }
  if (service.gte(1)) questions = [...questions, ...oq("leave-year")];
  steps.push(step(`Yearly leave: ${nEn(base)} days (${why.en})`, `الإجازة السنوية: ${nAr(base)} يوم (${why.ar})`, ["124"]));

  let entitlement = base;
  if (i.hazardous_or_remote) {
    entitlement = entitlement.plus(7);
    steps.push(step("Hazardous, unhealthy or remote work: +7 days", "شغل خطر أو مضر بالصحة أو في منطقة نائية: + ٧ أيام", ["124"]));
  }

  const remaining = Dec.max(entitlement.minus(taken), Dec.ZERO);
  steps.push(
    step(
      `Days left this year = ${nEn(entitlement)} − ${nEn(taken)} = ${nEn(remaining)}`,
      `الأيام المتبقية = ${nAr(entitlement)} − ${nAr(taken)} = ${nAr(remaining)}`,
      ["124", "128"],
    ),
  );
  const extra = { entitlement_days: entitlement, remaining_days: remaining };
  const notes = [
    {
      en: "At least 15 days must be taken each year, six of them in a row; the balance must be settled at least every three years (art. 125).",
      ar: "لازم تاخد ١٥ يوم على الأقل كل سنة منهم ٦ أيام متصلة، والرصيد يتسوى كل ٣ سنين على الأكتر (مادة ١٢٥).",
    },
  ];

  if (i.daily_wage == null) return result(null, steps, questions, notes, extra);
  const pay = leavePay({ days: remaining, daily_wage: i.daily_wage, refused_leave_in_writing: i.refused_leave_in_writing });
  return result(pay.amount, [...steps, ...pay.steps], [...questions, ...pay.openQuestions], notes, extra);
}

export interface LeavePayInput {
  days: N;
  daily_wage: N;
  refused_leave_in_writing?: boolean;
}

/** Pay owed for unused leave days when the contract ends (art. 125). */
export function leavePay(i: LeavePayInput): CalcResult {
  const days = dec(i.days, "days");
  if (i.refused_leave_in_writing) {
    return result(money(Dec.ZERO), [
      step("The worker refused the leave in writing, so the right to its pay lapses.", "العامل رفض الإجازة كتابة، فسقط حقه في مقابلها.", ["125"], money(Dec.ZERO)),
    ]);
  }
  const wage = dec(i.daily_wage, "daily_wage");
  const value = money(wage.times(days));
  return result(
    value,
    [
      step(
        `If the contract ends before the balance is used, its pay is owed: ${nEn(days)} × ${nEn(money(wage))}`,
        `لو العلاقة انتهت قبل ما الرصيد يخلص، يستحق أجره: ${nAr(days)} × ${nAr(money(wage))}`,
        ["125"],
        value,
      ),
    ],
    oq("daily-wage", "wage-basis"),
    [],
    { days },
  );
}

// --- overtime (overtime.py) ---------------------------------------------------

export interface OvertimeInput {
  hourly_wage?: N | null;
  day_hours?: N;
  night_hours?: N;
  rest_days_worked?: N;
  holiday_days_worked?: N;
  daily_wage?: N | null;
  monthly_wage?: N | null;
}

export function overtime(i: OvertimeInput): CalcResult {
  const steps: Step[] = [];
  let questions: OpenQuestion[] = oq("wage-basis");
  const monthly = i.monthly_wage != null ? dec(i.monthly_wage, "monthly_wage") : null;
  let hourly: Dec;
  if (i.hourly_wage != null) {
    hourly = dec(i.hourly_wage, "hourly_wage");
  } else if (monthly !== null) {
    hourly = monthly.div(30).div(8);
    questions = [...oq("hourly-wage"), ...questions];
    steps.push(
      step(
        `Hourly wage (assumption) = monthly wage ÷ 30 days ÷ 8 hours = ${nEn(monthly)} ÷ 30 ÷ 8 = ${nEn(money(hourly))}`,
        `أجر الساعة (افتراض) = الأجر الشهري ÷ ٣٠ يوم ÷ ٨ ساعات = ${nAr(monthly)} ÷ ٣٠ ÷ ٨ = ${nAr(money(hourly))}`,
        ["2", "117"],
      ),
    );
  } else {
    throw new RangeError("give hourly_wage or monthly_wage");
  }
  let dailyIn = i.daily_wage ?? null;
  if (dailyIn == null && monthly !== null) dailyIn = monthly.div(30);

  const dayH = dec(i.day_hours ?? 0, "day_hours");
  const nightH = dec(i.night_hours ?? 0, "night_hours");
  const restD = dec(i.rest_days_worked ?? 0, "rest_days_worked");
  const holD = dec(i.holiday_days_worked ?? 0, "holiday_days_worked");
  if ((!restD.isZero() || !holD.isZero()) && dailyIn == null) throw new RangeError("daily_wage is needed for rest-day or holiday work");

  let total = Dec.ZERO;
  const H = { en: nEn(money(hourly)), ar: nAr(money(hourly)) };
  if (!dayH.isZero()) {
    const a = dayH.times(hourly).times("1.35");
    total = total.plus(a);
    steps.push(
      step(
        `Daytime overtime: at least the hourly wage + 35% = ${nEn(dayH)} × ${H.en} × 1.35`,
        `ساعات إضافية بالنهار: لا تقل عن أجر الساعة + ٣٥٪ = ${nAr(dayH)} × ${H.ar} × ١٫٣٥`,
        ["121"],
        money(a),
      ),
    );
  }
  if (!nightH.isZero()) {
    const a = nightH.times(hourly).times("1.70");
    total = total.plus(a);
    steps.push(
      step(
        `Night overtime (sunset to sunrise): at least the hourly wage + 70% = ${nEn(nightH)} × ${H.en} × 1.70`,
        `ساعات إضافية بالليل (من الغروب للشروق): لا تقل عن أجر الساعة + ٧٠٪ = ${nAr(nightH)} × ${H.ar} × ١٫٧`,
        ["1", "121"],
        money(a),
      ),
    );
  }
  if (!restD.isZero()) {
    const daily = dec(dailyIn!, "daily_wage");
    const a = restD.times(daily);
    total = total.plus(a);
    steps.push(
      step(
        `Work on the weekly rest day: one extra day's wage per day, plus a substitute day off the next week = ${nEn(restD)} × ${nEn(money(daily))}`,
        `الشغل في يوم الراحة الأسبوعية: أجر يوم زيادة عن كل يوم، ويوم تاني بداله في الأسبوع اللي بعده = ${nAr(restD)} × ${nAr(money(daily))}`,
        ["120", "121"],
        money(a),
      ),
    );
    questions = [...questions, ...oq("rest-day-pay")];
  }
  if (!holD.isZero()) {
    const daily = dec(dailyIn!, "daily_wage");
    const a = holD.times(daily).times(2);
    total = total.plus(a);
    steps.push(
      step(
        `Work on a public holiday: twice the day's wage on top of it = ${nEn(holD)} × ${nEn(money(daily))} × 2 (or a substitute day, if the worker asks in writing)`,
        `الشغل في الأعياد والعطلات الرسمية: مثلين أجر اليوم فوق أجره = ${nAr(holD)} × ${nAr(money(daily))} × ٢ (أو يوم تاني بداله بطلب كتابي من العامل)`,
        ["129"],
        money(a),
      ),
    );
  }
  if (dailyIn != null) questions = [...questions, ...oq("daily-wage")];
  const notes = [
    {
      en: "Overtime is allowed only for unusual work needs or exceptional circumstances, reported to the labour office within seven days; time at work may not exceed 12 hours a day (art. 121).",
      ar: "الساعات الإضافية مسموحة بس لمقتضيات عمل غير عادية أو ظروف استثنائية، مع إخطار مكتب العمل خلال ٧ أيام، وما ينفعش الوجود في الشغل يزيد عن ١٢ ساعة في اليوم (مادة ١٢١).",
    },
  ];
  return result(money(total), steps, questions, notes, {}, true);
}

// --- wages due (wages.py) -----------------------------------------------------

export function wagesDue(i: { monthly_wage: N; days: N }): CalcResult {
  const daily = dec(i.monthly_wage, "monthly_wage").div(30);
  const n = dec(i.days, "days");
  const value = money(daily.times(n));
  return result(
    value,
    [
      step(`Daily wage = monthly wage ÷ 30 = ${nEn(money(daily))}`, `الأجر اليومي = الأجر الشهري ÷ ٣٠ = ${nAr(money(daily))}`, ["2"]),
      step(`Wages for days worked and not paid = ${nEn(n)} × ${nEn(money(daily))}`, `أجر أيام الشغل اللي ما اتقبضتش = ${nAr(n)} × ${nAr(money(daily))}`, ["108"], value),
    ],
    oq("daily-wage", "wage-basis"),
  );
}

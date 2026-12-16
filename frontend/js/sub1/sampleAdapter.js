/**
 * sub1 샘플 어댑터: sampleData.js(data/processed/sub1 집계, 원·명 단위)로 백엔드 API 와 "같은 모양"의 응답을 만든다.
 * - 백엔드가 꺼져 있거나 ?data=sample 일 때만 쓴다. 화면(main.js)은 어느 쪽에서 왔는지 모른다.
 * - 계산 규칙은 backend/app/services/sub1.py 와 한 줄씩 대응한다. 한쪽을 고치면 다른 쪽도 고친다.
 *   (같은 조건이면 /api/sub1/summary·/overview 응답과 값이 똑같아야 한다. 확인: docs/prompt_retro/sub1_보완작업기록.md 7단계,
 *    sub1.md 5.7 — summary 2,184개·overview 872개 조건 일치)
 * - 응답 키는 카멜케이스, 금액은 원, 인원은 명, 자료가 없으면 null (sub1.md 5.7 API 계약).
 */

const ALL = '전체';
const DOWNLOADED_AT_FALLBACK = '2026-12-08';
const COVID_FROM = '202002';
const COVID_TO = '202212';
const MIN_COUNT = 30;
const VERY_SMALL_COUNT = 10;
const INDEX_FOREIGN_FROM = '2023';
const TOP_N = 10;
const TOP_DONGS = 5;   // overview 의 유형별 상위 읍면동 수
const LODGING = '숙박업';
// 지도 구역: backend/app/models/sub1.py 의 ZONES 와 같다 (Q16)
const ZONES = [
  ['제주 시내', 'coast', ['일도1동', '일도2동', '이도1동', '이도2동', '삼도1동', '삼도2동', '용담1동', '용담2동',
    '건입동', '화북동', '삼양동', '연동', '노형동', '외도동', '이호동', '도두동']],
  ['제주 중산간', 'mountain', ['아라동', '오라동', '봉개동']],
  ['북동부 해안', 'coast', ['조천읍', '구좌읍']],
  ['북서부 해안', 'coast', ['애월읍', '한림읍', '한경면']],
  ['남동부 해안', 'coast', ['성산읍', '표선면', '남원읍']],
  ['서귀포 시내', 'coast', ['송산동', '정방동', '중앙동', '천지동', '효돈동', '영천동', '동홍동', '서홍동',
    '대륜동', '대천동', '중문동', '예래동']],
  ['남서부 해안', 'coast', ['대정읍', '안덕면']],
  ['부속 섬', 'island', ['우도면', '추자면']],
];

/* ───────── 계산 규칙 (services/sub1.py 와 같음) ───────── */

const sumPresent = (values) => {
  let total = 0;
  let has = false;
  values.forEach((value) => {
    if (value === null || value === undefined) return;
    total += value;
    has = true;
  });
  return has ? total : null;
};

const growth = (now, before, nowCount = null, beforeCount = null) => {
  if (now === null || before === null || before === undefined || before === 0) return null;
  if ([nowCount, beforeCount].some((count) => count !== null && count < VERY_SMALL_COUNT)) return null;
  return (now / before - 1) * 100;
};

const sampleLevel = (count) => (count < VERY_SMALL_COUNT ? 'very_small' : count < MIN_COUNT ? 'small' : 'ok');

// [이름, 이상치 뺀 금액, 합산 건수] → 순위 대상만 금액 큰 순서 (Array.sort 는 안정 정렬이라 같은 금액이면 원래 순서)
const rankItems = (items) => items
  .filter(([, amount, count]) => amount !== null && amount !== undefined && count >= MIN_COUNT)
  .map(([name, amount]) => [name, amount])
  .sort((a, b) => b[1] - a[1]);

const calcIndex = (amounts, visitors, counts, candidates) => {
  const totals = new Map();
  amounts.forEach((byMonth, code) => {
    let people = 0;
    byMonth.forEach((_, month) => { people += visitors.get(code)?.get(month) || 0; });
    let amount = 0;
    byMonth.forEach((value) => { amount += value; });
    totals.set(code, [amount, people]);
  });
  let allAmount = 0;
  let allPeople = 0;
  totals.forEach(([amount, people]) => {
    if (people) allAmount += amount;
    allPeople += people;
  });
  if (!allAmount || !allPeople) return [];
  const base = allAmount / allPeople;
  const result = [];
  candidates.forEach((code) => {
    if (!totals.has(code) || (counts.get(code) || 0) < MIN_COUNT) return;
    const [amount, people] = totals.get(code);
    if (people) result.push([code, amount / people / base * 100]);
  });
  return result.sort((a, b) => b[1] - a[1]);
};

const monthsLabel = (year, months) => (months.length === 12
  ? `${year}년`
  : `${year}년 ${Number(months[0].slice(4))}~${Number(months[months.length - 1].slice(4))}월`);

/* ───────── 어댑터 ───────── */

export const createSampleSource = (SAMPLE) => {
  const { months, types, industries, areas, dongs } = SAMPLE;
  const years = [...new Set(months.map((ym) => ym.slice(0, 4)))].sort();
  const monthIndex = new Map(months.map((ym, m) => [ym, m]));
  const outlierSet = new Set(SAMPLE.outliers.map((cell) => cell.join('-')));
  const isOutlier = (d, t, i, m) => outlierSet.has(`${d}-${t}-${i}-${m}`);
  const dongByName = new Map(dongs.map((dong, d) => [dong.name, d]));

  /*
   * repo.sum_card 와 같은 역할: (d, t, i, m) 셀을 key(d, t, i, m) 로 묶어 합친다. 셀이 없으면(null) 행이 없는 것과 같다.
   * 돌려주는 값: Map<key, { amount, useCount, outlierCount }>
   */
  const sumCard = ({ key, monthIdx, dongIdx, indIdx = null, typeIdx = null, excludeOutlier = false }) => {
    const result = new Map();
    const inds = indIdx ?? industries.map((_, i) => i);
    const tps = typeIdx ?? types.map((_, t) => t);
    dongIdx.forEach((d) => tps.forEach((t) => inds.forEach((i) => monthIdx.forEach((m) => {
      const amount = SAMPLE.amount[d][t][i][m];
      if (amount === null) return;
      const outlier = isOutlier(d, t, i, m);
      if (excludeOutlier && outlier) return;
      const k = key(d, t, i, m);
      const row = result.get(k) || { amount: 0, useCount: 0, outlierCount: 0 };
      row.amount += amount;
      row.useCount += SAMPLE.useCount[d][t][i][m] || 0;
      if (outlier) row.outlierCount += 1;
      result.set(k, row);
    }))));
    return result;
  };

  const options = {
    baseYm: months[months.length - 1],
    downloadedAt: SAMPLE.downloadedAt || DOWNLOADED_AT_FALLBACK,
    months: [...months],
    years,
    visitorTypes: [...types],
    industries: [...industries],
    areas: [...areas],
    dongs: dongs.map(({ code, name, sigungu, area }) => ({ code, name, sigungu, area })),
    zones: ZONES.map(([name, kind, members]) => ({ name, kind, dongs: [...members] })),
    outlierCells: SAMPLE.outliers.length,
    covidFrom: COVID_FROM,
    covidTo: COVID_TO,
    minCount: MIN_COUNT,
    verySmallCount: VERY_SMALL_COUNT,
    indexForeignFrom: INDEX_FOREIGN_FROM,
  };

  /* 조건 정리 (_resolve) */
  const resolve = (cond) => {
    let { sigungu = ALL, area = ALL, dong = ALL } = cond;
    const industry = cond.industry || ALL;
    if (dong !== ALL) {
      if (!dongByName.has(dong)) throw new Error(`없는 읍면동입니다: ${dong}`);
      ({ area, sigungu } = dongs[dongByName.get(dong)]);
    } else if (area !== ALL) {
      if (!areas.includes(area)) throw new Error(`없는 권역입니다: ${area}`);
      [sigungu] = area.split(' ');
    }
    if (industry !== ALL && !industries.includes(industry)) throw new Error(`없는 업종입니다: ${industry}`);
    const year = cond.year || years[years.length - 1];
    if (!years.includes(year)) throw new Error(`자료가 없는 연도입니다: ${year}`);

    const matches = (x) => (sigungu === ALL || x.sigungu === sigungu) && (area === ALL || x.area === area)
      && (dong === ALL || x.name === dong);
    const scopeIdx = dongs.map((x, d) => (matches(x) ? d : -1)).filter((d) => d >= 0);
    const compareIdx = dong === ALL ? scopeIdx : dongs.map((x, d) => (x.area === area ? d : -1)).filter((d) => d >= 0);
    const yearMonths = months.filter((ym) => ym.startsWith(year));
    const prevYear = String(Number(year) - 1);
    const prevMonths = yearMonths.map((ym) => `${prevYear}${ym.slice(4)}`).filter((ym) => monthIndex.has(ym));

    const level = dong !== ALL ? 'dong' : area !== ALL ? 'area' : sigungu !== ALL ? 'sigungu' : 'jeju';
    const label = dong !== ALL ? dong : area !== ALL ? area : sigungu !== ALL ? sigungu : '제주 전체';
    return {
      scope: {
        sigungu, area, dong, level, label,
        compareArea: dong !== ALL ? area : null,
        year,
        yearLabel: monthsLabel(year, yearMonths),
        monthsInYear: yearMonths.length,
        prevYearLabel: prevMonths.length ? monthsLabel(prevYear, prevMonths) : null,
        industry,
        industryLabel: industry === ALL ? '모든 업종' : industry,
      },
      scopeIdx,
      compareIdx,
      ym: yearMonths.map((ym) => monthIndex.get(ym)),
      pm: prevMonths.map((ym) => monthIndex.get(ym)),
      indIdx: industry === ALL ? null : [industries.indexOf(industry)],
    };
  };

  /* _build_map: 읍면동 × 유형 합계(dt: 'd|t' → 행)로 구역 8개 + 읍면동 43곳 지도. summary·overview 공통 */
  const buildMap = (dt, scopeIdx) => {
    const ALL_T = types.map((_, t) => t);
    const inScope = new Set(scopeIdx);
    const zoneOf = new Map(ZONES.flatMap(([name, , members]) => members.map((dong) => [dong, name])));
    return {
      zones: ZONES.map(([name, , members]) => {
        const idx = members.map((dong) => dongByName.get(dong));
        const rows = idx.flatMap((d) => ALL_T.map((t) => dt.get(`${d}|${t}`)).filter(Boolean));
        const parts = ALL_T.map((t) => sumPresent(idx.map((d) => dt.get(`${d}|${t}`)?.amount ?? null)));
        return {
          name, parts, total: sumPresent(parts),
          useCount: rows.reduce((acc, row) => acc + row.useCount, 0),
          outlier: rows.some((row) => row.outlierCount > 0),
        };
      }),
      dongs: dongs.map((x, d) => {
        const parts = ALL_T.map((t) => dt.get(`${d}|${t}`)?.amount ?? null);
        return { name: x.name, zone: zoneOf.get(x.name), parts, total: sumPresent(parts), inScope: inScope.has(d) };
      }),
    };
  };

  /* calc_overview: 분석 기간 전체를 연도별로. cond.year 를 주면 그 해만 (selected + monthly) */
  const getOverviewNow = (cond) => {
    const pick = cond.year || null;   // null 이면 분석 기간 전체
    const r = resolve({ ...cond, year: pick || undefined });
    const ALL_T = types.map((_, t) => t);
    const monthsOf = new Map(years.map((y) => [y, months.map((ym, m) => (ym.startsWith(y) ? m : -1)).filter((m) => m >= 0)]));
    const labelOf = (y, idx) => monthsLabel(y, idx.map((m) => months[m]));
    const fullYears = years.filter((y) => monthsOf.get(y).length === 12);
    const lastYear = years[years.length - 1];
    const partialYear = monthsOf.get(lastYear).length < 12 ? lastYear : null;

    const cell = sumCard({ key: (d, t, i, m) => `${m}|${t}`, monthIdx: months.map((_, m) => m), dongIdx: r.scopeIdx, indIdx: r.indIdx });
    const amountOf = (list, t) => sumPresent(list.map((m) => cell.get(`${m}|${t}`)?.amount ?? null));
    const countOf = (list, t) => list.reduce((acc, m) => acc + (cell.get(`${m}|${t}`)?.useCount || 0), 0);

    const yearRows = years.map((y) => {
      const idx = monthsOf.get(y);
      const byType = ALL_T.map((t) => amountOf(idx, t));
      return { year: y, label: labelOf(y, idx), months: idx.length, byType, total: sumPresent(byType) };
    });

    const rankPool = r.scope.dong === ALL ? r.scopeIdx : r.compareIdx;
    const block = (label, blockYears, prevIdx = null, prevLabel = null) => {
      const ym = blockYears.flatMap((y) => monthsOf.get(y));
      const byType = ALL_T.map((t) => {
        const now = amountOf(ym, t);
        const g = prevIdx ? growth(now, amountOf(prevIdx, t), countOf(ym, t), countOf(prevIdx, t)) : null;
        return { visitorType: types[t], amount: now, growth: g };
      });
      const total = sumPresent(byType.map((item) => item.amount));
      const prevTotal = prevIdx ? sumPresent(ALL_T.map((t) => amountOf(prevIdx, t))) : null;
      const totalGrowth = prevIdx
        ? growth(total, prevTotal, ALL_T.reduce((acc, t) => acc + countOf(ym, t), 0), ALL_T.reduce((acc, t) => acc + countOf(prevIdx, t), 0))
        : null;

      const ti = sumCard({ key: (d, t, i) => `${t}|${i}`, monthIdx: ym, dongIdx: r.scopeIdx });
      const typeShare = ALL_T.map((t) => {
        const parts = industries.map((_, i) => ti.get(`${t}|${i}`)?.amount ?? null);
        return { label: types[t], path: null, parts, total: parts.reduce((acc, v) => acc + (v || 0), 0), active: false };
      });

      const ex = sumCard({ key: (d, t) => `${d}|${t}`, monthIdx: ym, dongIdx: rankPool, indIdx: r.indIdx, excludeOutlier: true });
      const counts = sumCard({ key: (d, t) => `${d}|${t}`, monthIdx: ym, dongIdx: rankPool, indIdx: r.indIdx });
      const topDongs = ALL_T.map((t) => {
        const ranked = rankItems(rankPool.map((d) => [d, ex.get(`${d}|${t}`)?.amount ?? null, counts.get(`${d}|${t}`)?.useCount || 0]));
        const items = ranked.map(([d, amount], k) => ({ name: dongs[d].name, amount, share: null, rank: k + 1, rankOf: ranked.length }));
        const shown = items.slice(0, TOP_DONGS);
        const selected = items.find((item) => item.name === r.scope.dong);
        if (selected && !shown.includes(selected)) shown.push(selected);
        return shown;
      });
      return {
        label, years: blockYears, total, byType,
        prevLabel, prevTotal, growth: totalGrowth, typeShare, topDongs,
      };
    };

    const scopeBase = {
      sigungu: r.scope.sigungu, area: r.scope.area, dong: r.scope.dong, level: r.scope.level, label: r.scope.label,
      compareArea: r.scope.compareArea, industry: r.scope.industry, industryLabel: r.scope.industryLabel,
    };
    if (pick) {
      // 연도를 고르면: 그 해 한 묶음(전년 같은 달 대비) + 월별 금액, 지도도 그 해
      const selected = block(r.scope.yearLabel, [pick], r.pm.length ? r.pm : null, r.scope.prevYearLabel);
      const monthly = r.ym.map((m) => {
        const byType = ALL_T.map((t) => amountOf([m], t));
        return { year: months[m], label: `${Number(months[m].slice(4))}월`, months: 1, byType, total: sumPresent(byType) };
      });
      const dtYear = sumCard({ key: (d, t) => `${d}|${t}`, monthIdx: r.ym, dongIdx: dongs.map((_, d) => d), indIdx: r.indIdx });
      return {
        scope: { ...scopeBase, periodLabel: selected.label, year: pick },
        total: selected.total,
        byType: selected.byType.map((item) => item.amount),
        years: yearRows,
        full: null,
        partial: null,
        selected,
        monthly,
        map: buildMap(dtYear, r.scopeIdx),
      };
    }

    const full = fullYears.length
      ? block(fullYears.length > 1 && Number(fullYears[fullYears.length - 1]) - Number(fullYears[0]) + 1 === fullYears.length
        ? `${fullYears[0]}~${fullYears[fullYears.length - 1]}년` : `${fullYears.join('·')}년`, fullYears)
      : null;
    let partial = null;
    if (partialYear) {
      const idx = monthsOf.get(partialYear);
      const prevYear = String(Number(partialYear) - 1);
      const prevMonths = idx.map((m) => `${prevYear}${months[m].slice(4)}`).filter((ym) => monthIndex.has(ym));
      const prevIdx = prevMonths.map((ym) => monthIndex.get(ym));
      partial = block(labelOf(partialYear, idx), [partialYear], prevIdx.length ? prevIdx : null,
        prevIdx.length ? monthsLabel(prevYear, prevMonths) : null);
    }

    const dt = sumCard({ key: (d, t) => `${d}|${t}`, monthIdx: months.map((_, m) => m), dongIdx: dongs.map((_, d) => d), indIdx: r.indIdx });
    const byTypeAll = ALL_T.map((t) => sumPresent(yearRows.map((row) => row.byType[t])));
    const first = months[0];
    const last = months[months.length - 1];
    return {
      scope: { ...scopeBase, periodLabel: `${first.slice(0, 4)}.${first.slice(4)}~${last.slice(0, 4)}.${last.slice(4)}`, year: null },
      total: sumPresent(byTypeAll),
      byType: byTypeAll,
      years: yearRows,
      full,
      partial,
      selected: null,
      monthly: null,
      map: buildMap(dt, r.scopeIdx),
    };
  };

  /* calc_summary */
  const getSummaryNow = (cond) => {
    const r = resolve(cond);
    const { ym, pm } = r;
    const ALL_T = types.map((_, t) => t);
    const allMonthIdx = months.map((_, m) => m);

    // 1) 유형 × 월
    const cell = sumCard({ key: (d, t, i, m) => `${m}|${t}`, monthIdx: allMonthIdx, dongIdx: r.scopeIdx, indIdx: r.indIdx });
    const amountAt = (m, tps = ALL_T) => sumPresent(tps.map((t) => cell.get(`${m}|${t}`)?.amount ?? null));
    const countAt = (m, tps = ALL_T) => tps.reduce((acc, t) => acc + (cell.get(`${m}|${t}`)?.useCount || 0), 0);
    const period = (list, tps = ALL_T) => [sumPresent(list.map((m) => amountAt(m, tps))), list.reduce((acc, m) => acc + countAt(m, tps), 0)];

    // 2) 추이
    const trend = ALL_T.map((t) => {
      const amounts = allMonthIdx.map((m) => amountAt(m, [t]));
      let last = amounts.length - 1;
      while (last >= 0 && amounts[last] === null) last -= 1;
      let latest = null;
      if (last >= 0) {
        const before = last >= 12 ? amounts[last - 12] : null;
        const g = growth(amounts[last], before, countAt(last, [t]), last >= 12 ? countAt(last - 12, [t]) : null);
        latest = { yearMonth: months[last], amount: amounts[last], growth: g };
      }
      return {
        visitorType: types[t],
        amounts,
        outliers: allMonthIdx.map((m) => (cell.get(`${m}|${t}`)?.outlierCount || 0) > 0),
        latest,
      };
    });

    // 3) KPI
    const [total, totalCount] = period(ym);
    const [prev, prevCount] = pm.length ? period(pm) : [null, null];
    const byType = ALL_T.map((t) => {
      const [now, nowCount] = period(ym, [t]);
      const [before, beforeCount] = pm.length ? period(pm, [t]) : [null, null];
      return { visitorType: types[t], amount: now, growth: growth(now, before, nowCount, beforeCount) };
    });
    const tourist = (byType[1].amount || 0) + (byType[2].amount || 0);

    let topIndustry = null;
    if (r.scope.industry === ALL) {
      const ex = sumCard({ key: (d, t, i) => i, monthIdx: ym, dongIdx: r.scopeIdx, excludeOutlier: true });
      const counts = sumCard({ key: (d, t, i) => i, monthIdx: ym, dongIdx: r.scopeIdx });
      const ranked = rankItems(industries.map((name, i) => [name, ex.get(i)?.amount ?? null, counts.get(i)?.useCount || 0]));
      const exTotal = sumPresent([...ex.values()].map((row) => row.amount));
      if (ranked.length) {
        const [name, amount] = ranked[0];
        topIndustry = { name, amount, share: exTotal ? amount / exTotal * 100 : null, rank: 1, rankOf: ranked.length };
      }
    }

    // 4) 읍면동 × 유형 (지도에 43곳 전체가 필요하다)
    const dt = sumCard({ key: (d, t) => `${d}|${t}`, monthIdx: ym, dongIdx: dongs.map((_, d) => d), indIdx: r.indIdx });
    const dongCount = new Map();
    dt.forEach((row, k) => {
      const d = Number(k.split('|')[0]);
      dongCount.set(d, (dongCount.get(d) || 0) + row.useCount);
    });

    let topDong = null;
    if (r.scope.industry !== ALL) {
      const rankPool = r.scope.dong === ALL ? r.scopeIdx : r.compareIdx;
      const ex = sumCard({ key: (d) => d, monthIdx: ym, dongIdx: rankPool, indIdx: r.indIdx, excludeOutlier: true });
      const ranked = rankItems(rankPool.map((d) => [d, ex.get(d)?.amount ?? null, dongCount.get(d) || 0]));
      if (r.scope.dong === ALL && ranked.length) {
        const [d, amount] = ranked[0];
        topDong = { name: dongs[d].name, amount, share: null, rank: 1, rankOf: ranked.length };
      } else if (r.scope.dong !== ALL) {
        const selected = dongByName.get(r.scope.dong);
        ranked.forEach(([d, amount], position) => {
          if (d === selected) topDong = { name: r.scope.dong, amount, share: null, rank: position + 1, rankOf: ranked.length };
        });
      }
    }

    const kpi = {
      total, prev, growth: growth(total, prev, totalCount, prevCount), byType,
      touristShare: total ? tourist / total * 100 : null, topIndustry, topDong,
    };

    // 5) 핵심 숫자
    const baseIndex = months.length - 1;
    const beforeIndex = baseIndex - 12;
    const latest = {
      yearMonth: months[baseIndex],
      amount: amountAt(baseIndex),
      growth: growth(amountAt(baseIndex), beforeIndex >= 0 ? amountAt(beforeIndex) : null,
        countAt(baseIndex), beforeIndex >= 0 ? countAt(beforeIndex) : null),
    };
    const monthEx = sumCard({ key: (d, t, i, m) => m, monthIdx: ym, dongIdx: r.scopeIdx, indIdx: r.indIdx, excludeOutlier: true });
    const monthRanked = rankItems(ym.map((m) => [m, monthEx.get(m)?.amount ?? null, countAt(m)]));
    const monthValue = ([m, amount]) => ({ yearMonth: months[m], amount, growth: null });
    const takeaways = {
      latest,
      peak: monthRanked.length ? monthValue(monthRanked[0]) : null,
      low: monthRanked.length ? monthValue(monthRanked[monthRanked.length - 1]) : null,
    };

    // 6) 유형별 업종 구성 (업종 조건 무시)
    const ti = sumCard({ key: (d, t, i) => `${t}|${i}`, monthIdx: ym, dongIdx: r.scopeIdx });
    const typeShare = ALL_T.map((t) => {
      const parts = industries.map((_, i) => ti.get(`${t}|${i}`)?.amount ?? null);
      return { label: types[t], path: null, parts, total: parts.reduce((acc, v) => acc + (v || 0), 0), active: false };
    });

    // 7) 지역 비교
    const typeParts = (idx) => {
      const parts = ALL_T.map((t) => sumPresent(idx.map((d) => dt.get(`${d}|${t}`)?.amount ?? null)));
      return [parts, parts.reduce((acc, v) => acc + (v || 0), 0)];
    };
    const { level } = r.scope;
    let rows = [];
    let title;
    if (level === 'jeju' || level === 'sigungu') {
      areas.forEach((area) => {
        if (level === 'sigungu' && !area.startsWith(r.scope.sigungu)) return;
        const [parts, subTotal] = typeParts(dongs.map((x, d) => (x.area === area ? d : -1)).filter((d) => d >= 0));
        rows.push({ label: area, path: { area }, parts, total: subTotal, active: false });
      });
      title = `${r.scope.label} 권역(제공처 구분)`;
    } else {
      rows = r.compareIdx.map((d) => {
        const [parts, subTotal] = typeParts([d]);
        return { label: dongs[d].name, path: { dong: dongs[d].name }, parts, total: subTotal, active: dongs[d].name === r.scope.dong };
      });
      rows.sort((a, b) => b.total - a.total);
      title = `${r.scope.area} 읍면동`;
    }

    // 8) 읍면동 표
    const tableCell = (d, tps) => {
      const present = tps.map((t) => dt.get(`${d}|${t}`)).filter(Boolean);
      const count = present.reduce((acc, row) => acc + row.useCount, 0);
      return {
        amount: sumPresent(present.map((row) => row.amount)),
        useCount: count,
        sample: sampleLevel(count),
        outlier: present.some((row) => row.outlierCount > 0),
      };
    };
    const table = r.compareIdx.map((d) => ({
      dong: dongs[d].name,
      active: dongs[d].name === r.scope.dong,
      cells: [...ALL_T.map((t) => tableCell(d, [t])), tableCell(d, ALL_T)],
    }));
    table.sort((a, b) => (b.cells[3].amount || 0) - (a.cells[3].amount || 0));

    // 8-1) 지도: 구역(지역 조건 무시, 고른 지역은 inScope)
    const map = buildMap(dt, r.scopeIdx);

    // 9) 방문 대비 소비 지수
    const index = calcIndexPair(r);

    // 10) 방문객
    const visitors = calcVisitors(r);

    let outlierInScope = 0;
    ym.forEach((m) => ALL_T.forEach((t) => { outlierInScope += cell.get(`${m}|${t}`)?.outlierCount || 0; }));

    return {
      scope: r.scope, kpi, trend, takeaways, typeShare,
      regionShare: { title, rows }, index, table, map, visitors, outlierInScope,
    };
  };

  const calcIndexPair = (r) => {
    const allDongs = dongs.map((_, d) => d);
    const result = {};
    [['domestic', 1, 0], ['foreign', 2, 1]].forEach(([kind, t, visitorKind]) => {
      if (kind === 'foreign' && r.scope.year < INDEX_FOREIGN_FROM) {
        result[kind] = { blocked: true, items: [], count: 0 };
        return;
      }
      const indIdx = industries.map((name, i) => (kind === 'foreign' && name === LODGING ? -1 : i)).filter((i) => i >= 0);
      const cells = sumCard({ key: (d, tt, i, m) => `${d}|${m}`, monthIdx: r.ym, dongIdx: allDongs, typeIdx: [t], indIdx, excludeOutlier: true });
      const amounts = new Map();
      cells.forEach((row, k) => {
        const [d, m] = k.split('|').map(Number);
        if (!amounts.has(d)) amounts.set(d, new Map());
        amounts.get(d).set(m, row.amount);
      });
      const people = new Map(allDongs.map((d) => [d, new Map(r.ym.map((m) => [m, SAMPLE.visitors[d][visitorKind][m]]))]));
      const countRows = sumCard({ key: (d) => d, monthIdx: r.ym, dongIdx: allDongs, typeIdx: [t], indIdx });
      const counts = new Map([...countRows].map(([d, row]) => [d, row.useCount]));
      const ranked = calcIndex(amounts, people, counts, r.compareIdx);
      const items = ranked.map(([d, value], k) => ({ name: dongs[d].name, value, rank: k + 1 }));
      const shown = items.slice(0, TOP_N);
      const selected = items.find((item) => item.name === r.scope.dong);
      if (selected && !shown.includes(selected)) shown.push(selected);
      result[kind] = { blocked: false, items: shown, count: items.length };
    });
    return result;
  };

  const calcVisitors = (r) => {
    const series = (kind) => months.map((_, m) => sumPresent(r.scopeIdx.map((d) => SAMPLE.visitors[d][kind][m])));
    const domestic = series(0);
    const foreign = series(1);
    const shares = months.map((_, m) => {
      if (domestic[m] === null || foreign[m] === null || domestic[m] + foreign[m] === 0) return null;
      return foreign[m] / (domestic[m] + foreign[m]) * 100;
    });
    let last = months.length - 1;
    while (last >= 0 && (domestic[last] === null || foreign[last] === null)) last -= 1;
    let takeaways;
    if (last < 0) {
      takeaways = { yearMonth: null, domestic: null, foreign: null, foreignShare: null, foreignShareDiff: null };
    } else {
      const before = last >= 12 ? last - 12 : null;
      const monthValue = (values) => ({
        yearMonth: months[last], amount: values[last], growth: growth(values[last], before !== null ? values[before] : null),
      });
      const diff = before !== null && shares[last] !== null && shares[before] !== null ? shares[last] - shares[before] : null;
      takeaways = { yearMonth: months[last], domestic: monthValue(domestic), foreign: monthValue(foreign), foreignShare: shares[last], foreignShareDiff: diff };
    }
    return { domestic, foreign, foreignShare: shares, takeaways };
  };

  /* 「AI에게 질문하기」 예시 응답에서 읍면동 하나의 소비를 물을 때 쓴다 */
  const dongBrief = (name, cond) => {
    const d = dongByName.get(name);
    const r = resolve({ ...cond, sigungu: ALL, area: ALL, dong: name });
    const rows = sumCard({ key: (dd, t) => t, monthIdx: r.ym, dongIdx: [d], indIdx: r.indIdx });
    const parts = types.map((_, t) => rows.get(t)?.amount ?? null);
    return { name, area: dongs[d].area, parts, total: sumPresent(parts) };
  };

  return {
    kind: 'sample',
    options,
    getSummary: async (cond) => getSummaryNow(cond),
    getSummaryNow,
    getOverview: async (cond) => getOverviewNow(cond),
    getOverviewNow,
    findDong: (question) => dongs.find((dong) => question.includes(dong.name))?.name || null,
    dongBrief,
  };
};

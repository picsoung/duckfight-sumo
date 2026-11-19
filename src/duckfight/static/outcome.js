// Share the referee's reason across live, replay and broadcast notices.
export function replaySeekTime(seconds, duration) {
  // HTML range steps are 5 ms; recorded timestamps are float32. Snap the last
  // half-step to the exact final frame rather than missing it by a few nanoseconds.
  return seconds >= duration - 0.0025 ? duration : seconds;
}

export function outcomeNotice(summary, round = null) {
  const single = summary.rules.max_rounds === 1;
  const result = round || summary.rounds.at(-1);
  const limit = `${summary.rules.time_limit}-second limit reached.`;
  if (!round && summary.status === 'void')
    return { title: 'MATCH VOID', detail: 'Simulator fault. No winner was awarded.' };
  const winner = round ? round.winner : summary.winner;
  if (winner != null)
    return { title: `CORNER ${'AB'[winner]} WINS`,
      detail: `${summary.policies[winner].name} · ${summary.score.join(' : ')}` };
  if (round || single) {
    const prefix = round && !single ? `Round ${round.number} · ` : '';
    if (result?.reason === 'timeout')
      return { title: 'DRAW · TIME LIMIT',
        detail: `${prefix}${limit} No ring-out was awarded.` };
    if (result?.reason === 'double_ringout')
      return { title: 'DRAW · DOUBLE RING-OUT',
        detail: `${prefix}Both ducks crossed the boundary together.` };
    if (result?.reason === 'simulation_fault')
      return { title: 'MATCH VOID', detail: 'Simulator fault. No winner was awarded.' };
    return { title: 'BOUT DRAWN', detail: 'No winner was awarded.' };
  }
  const allTimeouts = summary.rounds.length > 0 &&
    summary.rounds.every((item) => item.reason === 'timeout');
  return allTimeouts
    ? { title: 'MATCH DRAWN · TIME LIMIT',
      detail: `All ${summary.rounds.length} rounds reached the ${summary.rules.time_limit}-second limit. Score ${summary.score.join(' : ')}.` }
    : { title: 'MATCH DRAWN',
      detail: `Neither policy reached two wins in ${summary.rounds.length} rounds.${result?.reason === 'timeout' ? ' Final round: draw · time limit.' : ''}` };
}

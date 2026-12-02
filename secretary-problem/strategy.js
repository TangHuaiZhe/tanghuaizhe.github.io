'use strict';

const byId = (id) => document.getElementById(id);
const formatPercent = (value) => (100 * value).toFixed(2) + '%';
const limitingProbability = (ratio) => ratio > 0 && ratio < 1 ? -ratio * Math.log(ratio) : 0;
const chartX = (ratio) => 52 + 438 * ratio;
const chartY = (probability) => 220 - 500 * probability;
const optimalRatio = 1 / Math.E;
const ratioInput = byId('ratio');

const curve = Array.from({ length: 501 }, (_, index) => {
  const ratio = index / 500;
  return [chartX(ratio).toFixed(2), chartY(limitingProbability(ratio)).toFixed(2)].join(' ');
});
byId('probability-curve').setAttribute('d', 'M' + curve.join(' L'));

function showRatio(ratio) {
  const probability = limitingProbability(ratio);
  byId('ratio-output').value = formatPercent(ratio);
  byId('probability').value = formatPercent(probability);
  ratioInput.setAttribute('aria-valuetext', formatPercent(ratio));
  const x = chartX(ratio);
  const y = chartY(probability);
  byId('ratio-marker').setAttribute('d', 'M' + x + ' 220 V' + y);
  byId('probability-marker').setAttribute('cx', x);
  byId('probability-marker').setAttribute('cy', y);
}

ratioInput.addEventListener('input', () => showRatio(ratioInput.valueAsNumber / 100));
for (const [button, ratio] of [
  ['choose-now', 0],
  ['reset-ratio', optimalRatio],
  ['observe-all', 1],
]) {
  byId(button).addEventListener('click', () => {
    ratioInput.value = 100 * ratio;
    showRatio(ratio);
  });
}
showRatio(optimalRatio);

const countInput = byId('count');

function showStrategy() {
  const count = countInput.valueAsNumber;
  let bestProbability = 1 / count;
  let bestThresholds = [0];
  let harmonicTail = 0;
  // Build the harmonic tail once while checking every possible threshold.
  for (let rejected = count - 1; rejected >= 1; rejected--) {
    harmonicTail += 1 / rejected;
    const probability = rejected / count * harmonicTail;
    if (probability > bestProbability + 1e-12) {
      bestProbability = probability;
      bestThresholds = [rejected];
    } else if (Math.abs(probability - bestProbability) <= 1e-12) {
      bestThresholds.unshift(rejected);
    }
  }
  const rejected = bestThresholds[0];
  byId('count-output').value = count + ' 人';
  byId('optimal-count').value = rejected + ' 人';
  byId('optimal-probability').value = formatPercent(bestProbability);
  byId('optimal-ratio').value = formatPercent(rejected / count);
  byId('start-position').value = '第 ' + (rejected + 1) + ' 人';
  byId('observe-width').style.width = formatPercent(rejected / count);
  const tie = byId('tie-note');
  tie.hidden = bestThresholds.length < 2;
  tie.textContent = tie.hidden ? '' :
    '观察 ' + bestThresholds.join(' 或 ') + ' 人均为最优。图中显示观察人数较少的方案。';
}

countInput.addEventListener('input', showStrategy);
showStrategy();

window.addEventListener('load', async () => {
  const status = byId('math-status');
  try {
    if (!window.MathJax?.startup?.promise) throw new Error('公式组件未加载');
    await window.MathJax.startup.promise;
    status.remove();
  } catch {
    status.textContent = '公式渲染失败，请检查网络后刷新页面。';
    status.classList.add('error');
  }
});

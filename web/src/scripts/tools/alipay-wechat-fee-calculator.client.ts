// Per-tool client bundle: Alipay & Weixin Pay 200 RMB Foreign-Card Fee & Multi-Expense Budget Simulator.
// Zero innerHTML, 9-language localized output (zero hardcoded English strings).
import {
  calculatePaymentFees,
  calculateTripBudgetFees,
  type TripBudgetExpenseItem,
} from '../../lib/payment-fee';
import { clearChildren, onDomReady } from './dom-utils';

interface FeeClientLabels {
  weixinWaivedLabel: string;
  weixinChargedLabel: string;
  weixinSplitBody: string;
  alipaySimLabel: string;
  alipayUnverifiedText: string;
  bankFxResultLabel: string;
  totalEstimateLabel: string;
  checklistProgressSuffix: string;
  splitOneBillFmt: string;
  splitMultiBillFmt: string;
  alipaySimRuleFmt: string;
  budget: {
    removeBtn: string;
    chargeableBillsFmt: string;
    defaultRows: Array<{ label: string; amount: number; count: number }>;
  };
}

function initFeeCalculator(): void {
  const root = document.querySelector<HTMLElement>('[data-fee-tool]');
  if (!root) return;

  const labelsEl = document.querySelector<HTMLScriptElement>('#fee-labels-data');
  if (!labelsEl?.textContent) return;
  const labels = JSON.parse(labelsEl.textContent) as FeeClientLabels;

  const amountInput = root.querySelector<HTMLInputElement>('#fee-amount');
  const fxInput = root.querySelector<HTMLInputElement>('#fee-bank-fx');
  const simToggle = root.querySelector<HTMLInputElement>('#fee-sim-toggle');
  const simFields = root.querySelector<HTMLElement>('#fee-sim-fields');
  const simThreshold = root.querySelector<HTMLInputElement>('#fee-sim-threshold');
  const simRate = root.querySelector<HTMLInputElement>('#fee-sim-rate');
  const calcBtn = root.querySelector<HTMLButtonElement>('#fee-calc-btn');
  const weixinCard = root.querySelector<HTMLElement>('#fee-weixin-card');
  const weixinTotal = root.querySelector<HTMLElement>('#fee-weixin-total');
  const weixinDetail = root.querySelector<HTMLElement>('#fee-weixin-detail');
  const weixinFx = root.querySelector<HTMLElement>('#fee-weixin-fx');
  const weixinSplit = root.querySelector<HTMLElement>('#fee-weixin-split');
  const alipayCard = root.querySelector<HTMLElement>('#fee-alipay-card');
  const alipayTotal = root.querySelector<HTMLElement>('#fee-alipay-total');
  const alipayDetail = root.querySelector<HTMLElement>('#fee-alipay-detail');

  const computeSingle = () => {
    const simOn = Boolean(simToggle?.checked);
    if (simFields) simFields.hidden = !simOn;

    const res = calculatePaymentFees({
      amountRmb: Number(amountInput?.value),
      bankFxRatePct: Number(fxInput?.value),
      alipayCustomEnabled: simOn,
      alipayCustomThresholdRmb: Number(simThreshold?.value),
      alipayCustomRatePct: Number(simRate?.value),
    });

    if (!res.valid) {
      if (weixinTotal) weixinTotal.textContent = '—';
      if (alipayTotal) alipayTotal.textContent = '—';
      return;
    }

    if (weixinCard) weixinCard.dataset.tone = res.weixin.waived ? 'ok' : 'warn';
    if (weixinTotal) {
      weixinTotal.textContent = `${labels.totalEstimateLabel}: ¥${res.weixin.totalRmb.toFixed(2)}`;
    }
    if (weixinDetail) {
      weixinDetail.textContent = res.weixin.waived
        ? `${labels.weixinWaivedLabel}: ¥0.00`
        : `${labels.weixinChargedLabel}: ¥${res.weixin.appFeeRmb.toFixed(2)}`;
    }
    if (weixinFx) {
      weixinFx.textContent = `${labels.bankFxResultLabel}: ¥${res.bankFxFeeRmb.toFixed(2)}`;
    }
    if (weixinSplit) {
      weixinSplit.textContent = res.weixin.waived
        ? labels.splitOneBillFmt.replace('{amt}', res.amountRmb.toFixed(2))
        : `${labels.weixinSplitBody} ${labels.splitMultiBillFmt
            .replace('{count}', String(res.weixin.splitCount))
            .replace('{save}', res.weixin.splitSavingsRmb.toFixed(2))}`;
    }

    if (res.alipaySimulation) {
      if (alipayCard) alipayCard.dataset.tone = 'info';
      if (alipayTotal) {
        alipayTotal.textContent = `${labels.totalEstimateLabel}: ¥${res.alipaySimulation.totalRmb.toFixed(2)}`;
      }
      if (alipayDetail) {
        const ruleStr = labels.alipaySimRuleFmt
          .replace('{threshold}', String(res.alipaySimulation.thresholdRmb))
          .replace('{rate}', String(res.alipaySimulation.ratePct));
        alipayDetail.textContent = `${labels.alipaySimLabel} ${ruleStr}: ¥${res.alipaySimulation.appFeeRmb.toFixed(2)}`;
      }
    } else {
      if (alipayCard) alipayCard.dataset.tone = 'info';
      if (alipayTotal) alipayTotal.textContent = '—';
      if (alipayDetail) alipayDetail.textContent = labels.alipayUnverifiedText;
    }
  };

  // --- Multi-Expense Trip Budget Split Simulator ---
  const budgetRowsBody = root.querySelector<HTMLTableSectionElement>('#fee-budget-rows');
  const budgetAddBtn = root.querySelector<HTMLButtonElement>('#fee-budget-add');
  const budgetTotalOut = root.querySelector<HTMLElement>('#fee-budget-total');
  const budgetFeeOut = root.querySelector<HTMLElement>('#fee-budget-fee');
  const budgetSaveOut = root.querySelector<HTMLElement>('#fee-budget-savings');
  const budgetBillsOut = root.querySelector<HTMLElement>('#fee-budget-bills');

  const collectBudgetItems = (): TripBudgetExpenseItem[] => {
    if (!budgetRowsBody) return [];
    const rows = Array.from(budgetRowsBody.querySelectorAll<HTMLTableRowElement>('tr'));
    return rows.map((tr) => ({
      label: tr.querySelector<HTMLInputElement>('[data-budget-label]')?.value || '',
      amountRmb: Number(tr.querySelector<HTMLInputElement>('[data-budget-amount]')?.value || 0),
      count: Number(tr.querySelector<HTMLInputElement>('[data-budget-count]')?.value || 0),
    }));
  };

  const computeBudget = () => {
    const summary = calculateTripBudgetFees(collectBudgetItems(), Number(fxInput?.value || 0));
    if (budgetTotalOut) budgetTotalOut.textContent = `¥${summary.totalSpendRmb.toFixed(2)}`;
    if (budgetFeeOut) budgetFeeOut.textContent = `¥${summary.unsplitWeixinFeeRmb.toFixed(2)}`;
    if (budgetSaveOut) budgetSaveOut.textContent = `¥${summary.potentialSplitSavingsRmb.toFixed(2)}`;
    if (budgetBillsOut) {
      budgetBillsOut.textContent = labels.budget.chargeableBillsFmt
        .replace('{chargeable}', String(summary.chargeableTransactions))
        .replace('{total}', String(summary.totalTransactions));
    }
  };

  const appendBudgetRow = (row: { label: string; amount: number; count: number }) => {
    if (!budgetRowsBody) return;
    const tr = document.createElement('tr');

    const tdLabel = document.createElement('td');
    const inLabel = document.createElement('input');
    inLabel.type = 'text';
    inLabel.className = 'tool-input';
    inLabel.value = row.label;
    inLabel.setAttribute('data-budget-label', '');
    tdLabel.appendChild(inLabel);

    const tdAmt = document.createElement('td');
    const inAmt = document.createElement('input');
    inAmt.type = 'number';
    inAmt.min = '1';
    inAmt.step = '1';
    inAmt.className = 'tool-input';
    inAmt.dir = 'ltr';
    inAmt.value = String(row.amount);
    inAmt.setAttribute('data-budget-amount', '');
    inAmt.addEventListener('input', computeBudget);
    tdAmt.appendChild(inAmt);

    const tdCount = document.createElement('td');
    const inCount = document.createElement('input');
    inCount.type = 'number';
    inCount.min = '1';
    inCount.max = '99';
    inCount.step = '1';
    inCount.className = 'tool-input';
    inCount.dir = 'ltr';
    inCount.value = String(row.count);
    inCount.setAttribute('data-budget-count', '');
    inCount.addEventListener('input', computeBudget);
    tdCount.appendChild(inCount);

    const tdAct = document.createElement('td');
    const rmBtn = document.createElement('button');
    rmBtn.type = 'button';
    rmBtn.className = 'btn btn-glass btn-sm';
    rmBtn.textContent = labels.budget.removeBtn;
    rmBtn.addEventListener('click', () => {
      tr.remove();
      computeBudget();
    });
    tdAct.appendChild(rmBtn);

    tr.append(tdLabel, tdAmt, tdCount, tdAct);
    budgetRowsBody.appendChild(tr);
  };

  if (budgetRowsBody) {
    clearChildren(budgetRowsBody);
    for (const row of labels.budget.defaultRows) {
      appendBudgetRow(row);
    }
    budgetAddBtn?.addEventListener('click', () => {
      appendBudgetRow({ label: '', amount: 250, count: 1 });
      computeBudget();
    });
    computeBudget();
  }

  calcBtn?.addEventListener('click', () => {
    computeSingle();
    computeBudget();
  });
  amountInput?.addEventListener('input', computeSingle);
  fxInput?.addEventListener('input', () => {
    computeSingle();
    computeBudget();
  });
  simToggle?.addEventListener('change', computeSingle);
  simThreshold?.addEventListener('input', computeSingle);
  simRate?.addEventListener('input', computeSingle);
  computeSingle();

  const checklist = root.querySelector<HTMLElement>('[data-payment-checklist]');
  const progress = root.querySelector<HTMLElement>('#payment-checklist-progress');
  if (checklist && progress) {
    const boxes = Array.from(checklist.querySelectorAll<HTMLInputElement>('[data-check-item]'));
    const updateCount = () => {
      const done = boxes.filter((b) => b.checked).length;
      progress.textContent = `${done} / ${boxes.length} ${labels.checklistProgressSuffix}`;
    };
    boxes.forEach((b) => b.addEventListener('change', updateCount));
    updateCount();
  }
}

onDomReady(initFeeCalculator);

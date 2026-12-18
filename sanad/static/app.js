/* Sanad's browser client. No dependencies, external assets, or hosted inference. */
(() => {
  'use strict';

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
  const state = { documents: [], algorithms: [], report: null, queryBusy: false, compareBusy: false, evaluationBusy: false, reportLoaded: false, sourceFilter: '', workspace: 'ask', statusRequest: 0, sourcesPromise: null, sourcesLoaded: false, documentsFingerprint: null, corpusFingerprint: null, sourceOpenRequest: 0 };
  const labels = { hybrid: 'Hybrid lexical', bm25: 'BM25 baseline' };
  const finite = value => typeof value === 'number' && Number.isFinite(value);
  const labelFor = id => state.algorithms.find(item => item.id === id)?.label || (Object.hasOwn(labels, id) ? labels[id] : String(id || 'Unknown method'));
  const time = value => finite(value) && value >= 0 ? `${value < 10 ? value.toFixed(2) : value.toFixed(1)} ms` : 'Not recorded';
  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  };
  const announce = (message, lang = 'en') => {
    const live = $('#live-announcement');
    live.lang = lang;
    live.dir = lang === 'ar' ? 'rtl' : 'ltr';
    live.textContent = message;
  };
  const setError = (selector, message) => {
    const target = $(selector);
    target.replaceChildren();
    if (message) target.textContent = message;
    target.hidden = !message;
  };

  const digest = value => typeof value === 'string' && /^[a-f0-9]{64}$/i.test(value);
  const record = value => value !== null && typeof value === 'object' && !Array.isArray(value);
  const validReference = value => record(value) && typeof value.id === 'string' && value.id.length > 0 && typeof value.title === 'string' && typeof value.version === 'string' && value.version.length > 0 && digest(value.source_sha256);

  const validCitation = value => validReference(value) && typeof value.text === 'string';
  const validRelated = value => value.related_sources === undefined || (
    Array.isArray(value.related_sources) && value.related_sources.length <= 5 &&
    value.related_sources.every(item => validReference(item) && typeof item.title_ar === 'string') &&
    (!value.related_sources.length || (value.status === 'abstained' && !value.citations.length))
  );

  function observeCorpus(fingerprint, origin) {
    if (!digest(fingerprint) || state.corpusFingerprint === fingerprint) return;
    const changed = state.corpusFingerprint !== null;
    state.corpusFingerprint = fingerprint;
    if (state.report && state.report.corpus_fingerprint !== fingerprint) {
      state.report = null;
      state.reportLoaded = false;
      $('#download-evaluation').disabled = true;
      $('#evaluation-content').replaceChildren(el('p', 'large-empty card', 'The source snapshot changed. Load or run an evaluation for the current corpus.'));
      setError('#evaluation-error', 'The previous evaluation belonged to a different corpus snapshot. Run evaluation again.');
    }
    if (state.documentsFingerprint && state.documentsFingerprint !== fingerprint) {
      state.sourcesLoaded = false;
      state.documents = [];
      state.documentsFingerprint = null;
      if (origin !== 'sources') loadSources();
    }
    if (changed && origin !== 'status') loadStatus();
  }

  function validateReport(report) {
    if (!record(report) || !record(report.dataset) || !Array.isArray(report.results) || !report.results.length || !digest(report.corpus_fingerprint)) throw new Error('The server returned an invalid evaluation report.');
    if (state.corpusFingerprint && report.corpus_fingerprint !== state.corpusFingerprint) throw new Error('The evaluation belongs to a different corpus snapshot. Run evaluation again.');
    if (!['cases', 'answerable', 'unanswerable'].every(key => Number.isInteger(report.dataset[key]) && report.dataset[key] >= 0) || report.dataset.answerable + report.dataset.unanswerable !== report.dataset.cases) throw new Error('The evaluation returned inconsistent dataset counts.');
    const seen = new Set();
    for (const result of report.results) {
      if (!record(result) || !['bm25', 'hybrid'].includes(result.algorithm) || seen.has(result.algorithm) || !record(result.metrics) || !Array.isArray(result.cases) || result.cases.some(item => !record(item)) || result.cases.length !== report.dataset.cases) throw new Error('The server returned invalid evaluation method or case records.');
      seen.add(result.algorithm);
      for (const key of ['recall_at_3', 'mrr_at_3', 'abstention_accuracy', 'answerable_coverage']) if (!finite(result.metrics[key]) || result.metrics[key] < 0 || result.metrics[key] > 1) throw new Error(`The evaluation returned an invalid ${key} value.`);
      for (const key of ['p50_ms', 'p95_ms']) if (!finite(result.metrics[key]) || result.metrics[key] < 0) throw new Error(`The evaluation returned an invalid ${key} value.`);
    }
    if (report.challenge && (!record(report.challenge) || !Array.isArray(report.challenge.results) || report.challenge.results.some(result => !record(result) || !Array.isArray(result.cases) || result.cases.some(item => !record(item)) || !Number.isInteger(result.unsupported_cases) || !Number.isInteger(result.unsupported_source_matches) || result.unsupported_cases < 0 || result.unsupported_source_matches < 0 || result.unsupported_source_matches > result.unsupported_cases))) throw new Error('The report returned invalid review-probe records.');
  }

  async function request(path, options = {}, timeout = 45000) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeout);
    try {
      const response = await fetch(path, { ...options, signal: controller.signal, headers: { Accept: 'application/json', ...(options.body ? { 'Content-Type': 'application/json' } : {}), ...options.headers } });
      const body = await response.json().catch(error => {
        if (controller.signal.aborted) throw error;
        return null;
      });
      if (!response.ok) {
        const detail = typeof body?.detail === 'string' ? body.detail : typeof body?.error === 'string' ? body.error : `The server returned ${response.status}.`;
        const error = new Error(detail);
        error.status = response.status;
        throw error;
      }
      if (body === null) throw new Error('The server returned an unreadable response.');
      return body;
    } catch (error) {
      if (controller.signal.aborted || error.name === 'AbortError') throw new Error('The request timed out. The server may still be working; check it before retrying.');
      if (error instanceof TypeError) throw new Error('Could not reach the local server. Check that Sanad is running, then try again.');
      throw error;
    } finally {
      clearTimeout(timer);
    }
  }

  function setWorkspace(name, updateHash = true, focusTab = false) {
    const workspace = ['ask', 'evaluation', 'sources'].includes(name) ? name : 'ask';
    const focusedPanel = document.activeElement?.closest('.workspace-panel');
    const focusWasInHiddenPanel = focusedPanel && focusedPanel.id !== `panel-${workspace}`;
    if (state.workspace === 'sources' && workspace !== 'sources') state.sourceOpenRequest++;
    state.workspace = workspace;
    $$('.tab').forEach(tab => {
      const active = tab.dataset.workspace === workspace;
      tab.classList.toggle('active', active);
      tab.setAttribute('aria-selected', String(active));
      tab.tabIndex = active ? 0 : -1;
      if (active && focusTab) tab.focus();
    });
    $$('.workspace-panel').forEach(panel => { panel.hidden = panel.id !== `panel-${workspace}`; });
    if (focusWasInHiddenPanel) $(`#tab-${workspace}`).focus({ preventScroll: true });
    if (updateHash && window.location.hash !== `#${workspace}`) window.location.hash = workspace;
    if (workspace === 'evaluation' && !state.reportLoaded && !state.evaluationBusy) loadEvaluation();
  }

  $$('.tab').forEach((tab, index, tabs) => {
    tab.addEventListener('click', () => setWorkspace(tab.dataset.workspace));
    tab.addEventListener('keydown', event => {
      let next;
      if (event.key === 'ArrowRight') next = (index + 1) % tabs.length;
      else if (event.key === 'ArrowLeft') next = (index - 1 + tabs.length) % tabs.length;
      else if (event.key === 'Home') next = 0;
      else if (event.key === 'End') next = tabs.length - 1;
      else return;
      event.preventDefault();
      setWorkspace(tabs[next].dataset.workspace, true, true);
    });
  });
  $$('[data-open-workspace]').forEach(button => button.addEventListener('click', () => setWorkspace(button.dataset.openWorkspace, true, true)));
  window.addEventListener('hashchange', () => setWorkspace(window.location.hash.slice(1), false));
  $('.skip-link').addEventListener('click', event => {
    event.preventDefault();
    $('#workspace').focus({ preventScroll: true });
    $('#workspace').scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
  });

  $$('.example-chip').forEach(button => button.addEventListener('click', () => {
    $('#question').value = button.dataset.question;
    $('#question').focus();
    setError('#query-error', '');
  }));
  $('#question').addEventListener('keydown', event => {
    if (event.isComposing || event.keyCode === 229) return;
    if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      $('#query-form').requestSubmit();
    }
  });
  document.addEventListener('keydown', event => {
    if (event.isComposing || event.keyCode === 229) return;
    if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName) || event.target.isContentEditable) return;
    event.preventDefault();
    setWorkspace('ask');
    $('#question').focus();
  });
  $('#algorithm').addEventListener('change', () => {
    if (!$('#trace-details').hidden) return;
    $('#method-description').textContent = $('#algorithm').value === 'bm25' ? 'BM25 term-frequency baseline' : 'BM25 + character-level matching';
  });

  async function loadStatus() {
    const sequence = ++state.statusRequest;
    const startedCorpus = state.corpusFingerprint;
    try {
      const data = await request('/api/status');
      if (sequence !== state.statusRequest) return;
      if (!record(data) || !record(data.corpus) || !digest(data.corpus.fingerprint)) throw new Error('The server returned an invalid status response.');
      if (startedCorpus !== state.corpusFingerprint && state.corpusFingerprint && data.corpus.fingerprint !== state.corpusFingerprint) return;
      observeCorpus(data.corpus.fingerprint, 'status');
      $('#connection-badge').removeAttribute('title');
      $('#connection-badge').className = 'connection-badge connected';
      $('#connection-label').textContent = 'Local server ready';
      if (data.corpus) {
        $('#corpus-name').textContent = data.corpus.name || 'Waha Logistics';
        $('#document-count').textContent = finite(data.corpus.documents) ? data.corpus.documents : '—';
        $('#chunk-count').textContent = finite(data.corpus.chunks) ? data.corpus.chunks : '—';
      }
      if (data.version) $('#footer-version').textContent = `v${data.version}`;
      if (Array.isArray(data.algorithms) && data.algorithms.length) {
        state.algorithms = data.algorithms.filter(item => record(item) && ['hybrid', 'bm25'].includes(item.id) && typeof item.label === 'string');
        if (state.algorithms.length) {
          const selected = $('#algorithm').value;
          $('#algorithm').replaceChildren(...state.algorithms.map(item => {
            const option = el('option', '', item.label || labelFor(item.id));
            option.value = item.id;
            if (item.description) option.title = item.description;
            return option;
          }));
          $('#algorithm').value = state.algorithms.some(item => item.id === selected) ? selected : state.algorithms[0].id;
          $('#algorithm').dispatchEvent(new Event('change'));
        }
      }
      const available = data.generation?.available === true;
      $('#generate').disabled = !available;
      if (!available) $('#generate').checked = false;
      $('#generation-hint').textContent = available ? `${data.generation.model || 'Local model'} detected` : 'Local model unavailable';
      $('#generation-hint').title = available ? 'The server detected an installed model; inference is not yet verified. Optional passage selection is off by default.' : 'Retrieval and evaluation work without a language model.';
    } catch (error) {
      if (sequence !== state.statusRequest) return;
      $('#generate').disabled = true;
      $('#generate').checked = false;
      $('#connection-badge').className = 'connection-badge offline';
      $('#connection-label').textContent = 'Server unavailable';
      $('#connection-badge').title = error.message;
      $('#generation-hint').textContent = 'Model availability unknown';
    }
  }

  $('#query-form').addEventListener('submit', async event => {
    event.preventDefault();
    if (state.queryBusy || state.compareBusy) return;
    const question = $('#question').value.trim();
    if (!question) {
      setError('#query-error', 'Enter a question in Arabic or English to find evidence.');
      $('#question').focus();
      return;
    }
    if (question.length > 1000) {
      setError('#query-error', 'Keep your question to 1,000 characters.');
      return;
    }
    state.queryBusy = true;
    setError('#query-error', '');
    $('#ask-button').disabled = true;
    $('#compare-button').disabled = true;
    $('#ask-button').classList.add('loading');
    $('#ask-button span').textContent = 'Finding evidence';
    $('#answer-card').setAttribute('aria-busy', 'true');
    $('#answer-status').textContent = 'RETRIEVING';
    $('#answer-status').className = 'small-label';
    $('#trace-indicator').textContent = 'RUNNING';
    $('#trace-indicator').className = 'trace-indicator';
    $('#trace-details').hidden = true;
    $('#method-description').textContent = $('#algorithm').value === 'bm25' ? 'BM25 term-frequency baseline' : 'BM25 + character-level matching';
    const loading = el('div', 'answer-loading');
    loading.append(el('p', '', 'Following the question back to its sources…'));
    for (let i = 0; i < 3; i++) loading.append(el('div', 'skeleton-line'));
    $('#answer-content').replaceChildren(loading);
    announce('Finding supporting evidence.');
    const payload = { question, algorithm: $('#algorithm').value, generate: $('#generate').checked && !$('#generate').disabled, top_k: 3 };
    try {
      const data = await request('/api/query', { method: 'POST', body: JSON.stringify(payload) }, payload.generate ? 120000 : 45000);
      if (!['answered', 'evidence_found', 'abstained', 'blocked'].includes(data.status)) throw new Error('The server returned an unexpected answer format.');
      if (!record(data.trace) || !digest(data.trace.corpus_fingerprint) || !Array.isArray(data.citations) || data.citations.some(citation => !validCitation(citation)) || !validRelated(data)) throw new Error('The server returned invalid evidence records.');
      observeCorpus(data.trace.corpus_fingerprint, 'query');
      if ($('#connection-badge').classList.contains('offline')) loadStatus();
      renderAnswer(data);
      renderTrace(data.trace, data.algorithm, data.reason, data.support_assessment, data.generation);
      if (data.timing_notice) announce(data.timing_notice, data.trace.query_language);
      else announce(['answered', 'evidence_found'].includes(data.status) ? `Found ${Array.isArray(data.citations) ? data.citations.length : 0} matching source passages. Relevance is not verified.` : data.status === 'blocked' ? 'The request was blocked by a safety check.' : 'The system abstained because it could not support an answer.');
    } catch (error) {
      setError('#query-error', error.message);
      $('#answer-status').textContent = 'REQUEST FAILED';
      $('#answer-status').className = 'small-label warning';
      $('#trace-indicator').textContent = 'INTERRUPTED';
      const empty = el('div', 'answer-empty');
      const copy = el('div');
      copy.append(el('h4', '', 'No evidence was returned.'), el('p', '', 'Check the message above and retry when the local server is ready.'));
      empty.append(el('span', 'empty-symbol', '↳'), copy);
      $('#answer-content').replaceChildren(empty);
      announce('The evidence request failed.');
    } finally {
      state.queryBusy = false;
      $('#ask-button').disabled = false;
      $('#compare-button').disabled = false;
      $('#ask-button').classList.remove('loading');
      $('#ask-button span').textContent = 'Find evidence';
      $('#answer-card').setAttribute('aria-busy', 'false');
    }
  });

  $('#compare-button').addEventListener('click', async () => {
    if (state.queryBusy || state.compareBusy) return;
    const question = $('#question').value.trim();
    if (!question || question.length > 1000) {
      setError('#query-error', !question ? 'Enter a question to compare the two retrieval methods.' : 'Keep your question to 1,000 characters.');
      $('#question').focus();
      return;
    }
    state.compareBusy = true;
    $('#ask-button').disabled = true;
    $('#compare-button').disabled = true;
    $('#compare-button').textContent = 'Comparing…';
    setError('#query-error', '');
    setError('#comparison-error', '');
    $('#comparison-card').hidden = false;
    $('#comparison-card').setAttribute('aria-busy', 'true');
    const loading = el('div', 'answer-loading');
    loading.append(el('p', '', 'Running the same question through both lexical methods…'));
    $('#comparison-content').replaceChildren(loading);
    announce('Comparing baseline and hybrid retrieval. No model calls.');
    try {
      const response = await request('/api/compare', { method: 'POST', body: JSON.stringify({ question, top_k: 3 }) });
      if (!Array.isArray(response.results) || response.results.length !== 2 || !['bm25', 'hybrid'].every(id => response.results.some(item => record(item) && item.algorithm === id)) || response.generation_used !== false) throw new Error('The server returned an unexpected no-model comparison. Results were not displayed.');
      if (response.results.some(result => !record(result) || !record(result.trace) || !digest(result.trace.corpus_fingerprint) || !Array.isArray(result.citations) || result.citations.some(citation => !validCitation(citation)) || !validRelated(result)) || new Set(response.results.map(result => result.trace.corpus_fingerprint)).size !== 1) throw new Error('The server returned invalid or mixed-snapshot comparison records.');
      observeCorpus(response.results[0].trace.corpus_fingerprint, 'comparison');
      renderComparison(response);
      if ($('#connection-badge').classList.contains('offline')) loadStatus();
      announce('Comparison ready. Source matching and token coverage do not establish answer correctness.');
    } catch (error) {
      setError('#comparison-error', error.message);
      $('#comparison-content').replaceChildren(el('p', 'answer-note', 'No comparison was returned. You can retry with the same question.'));
      announce('The retrieval comparison failed.');
    } finally {
      state.compareBusy = false;
      $('#ask-button').disabled = false;
      $('#compare-button').disabled = false;
      $('#compare-button').textContent = 'Compare methods';
      $('#comparison-card').setAttribute('aria-busy', 'false');
    }
  });

  function appendTimingNotice(target, result) {
    if (!result.timing_notice) return;
    const note = el('p', 'answer-reason timing-notice', result.timing_notice);
    note.setAttribute('role', 'note');
    note.lang = result.trace.query_language;
    note.dir = note.lang === 'ar' ? 'rtl' : 'ltr';
    target.append(note);
  }

  function appendRelated(target, result) {
    if (!result.related_sources?.length) return;
    const ar = result.trace.query_language === 'ar';
    const list = el('details', 'comparison-trace related-sources');
    list.lang = ar ? 'ar' : 'en';
    list.dir = ar ? 'rtl' : 'ltr';
    list.append(el('summary', '', ar ? 'استعرض المصادر التي تطابق بعض الكلمات' : 'Inspect keyword matches'));
    for (const source of result.related_sources) {
      const button = el('button', 'citation-open', (ar && source.title_ar) || source.title);
      button.type = 'button';
      button.append(' · ', el('bdi', '', source.id));
      button.addEventListener('click', () => openSource(source, result.trace.corpus_fingerprint, true));
      const row = el('div');
      row.append(button);
      list.append(row);
    }
    target.append(list);
  }

  function renderComparison(response) {
    const target = $('#comparison-content');
    target.replaceChildren();
    const question = el('p', 'answer-question', response.question);
    question.dir = 'auto';
    if (/^[^a-zA-Z]*[\u0600-\u06ff]/.test(response.question || '')) question.lang = 'ar';
    target.append(question, el('p', 'comparison-caveat', 'Scores use different scales and cannot be compared across methods. A source match or high lexical token coverage is not verified relevance or confidence.'));
    const grid = el('div', 'comparison-grid');
    response.results.forEach(result => {
      const method = el('section', 'comparison-method');
      method.dataset.algorithm = result.algorithm;
      method.append(el('h4', '', labelFor(result.algorithm)));
      const summary = el('div', 'comparison-summary');
      summary.append(el('span', '', ({ evidence_found: 'Source match', answered: 'Source match', abstained: 'Abstained', blocked: 'Blocked' }[result.status] || 'Unknown status')), el('span', '', time(result.trace?.latency_ms)));
      method.append(summary);
      appendTimingNotice(method, result);
      const citations = Array.isArray(result.citations) ? result.citations : [];
      if (result.related_sources?.length) {
        const explanation = el('p', 'answer-note', result.answer);
        explanation.dir = 'auto';
        explanation.lang = result.trace.query_language;
        method.append(explanation);
        appendRelated(method, result);
      } else if (!citations.length) method.append(el('p', 'answer-note', 'No source matches were returned.'));
      citations.forEach((citation, index) => {
        const source = el('article', 'comparison-source');
        const title = el('h5', '', `${index + 1}. ${citation.title || citation.id || 'Untitled source'}`);
        const metadata = el('p', 'citation-id', `${citation.id || 'Unknown source'}${citation.version ? ` · version ${citation.version}` : ''}${Number.isInteger(citation.rank) ? ` · raw rank ${citation.fusion_rank ?? citation.rank}` : ''}`);
        const score = el('p', 'comparison-score', finite(citation.score) ? `Within-method score: ${citation.score.toFixed(3)}` : 'Score not returned');
        const actions = el('div', 'comparison-source-actions');
        const open = el('button', 'citation-open', 'Read source ↗');
        open.type = 'button';
        open.setAttribute('aria-label', citationActionName('Read source', citation, labelFor(result.algorithm)));
        open.addEventListener('click', () => openSource(citation, result.trace?.corpus_fingerprint));
        actions.append(open);
        source.append(title, metadata, score, actions);
        addCitationCopy(citation, result.trace?.corpus_fingerprint, actions, source, labelFor(result.algorithm));
        method.append(source);
      });
      const trace = el('details', 'comparison-trace');
      trace.append(el('summary', '', 'Inspect lexical match'));
      const fields = el('dl', 'trace-extra');
      appendLexicalTrace(result.trace || {}, fields);
      trace.append(fields);
      method.append(trace);
      grid.append(method);
    });
    target.append(grid);
    const overlap = el('details', 'comparison-overlap');
    overlap.append(el('summary', '', 'Compare source overlap'));
    const fields = el('dl', 'trace-extra');
    [['Shared source IDs', 'shared_source_ids'], ['Baseline-only IDs', 'baseline_only_ids'], ['Hybrid-only IDs', 'hybrid_only_ids']].forEach(([label, key]) => {
      const ids = response.comparison?.[key];
      fields.append(el('dt', '', label), el('dd', '', Array.isArray(ids) ? ids.length ? ids.join(', ') : 'None' : 'Not returned'));
    });
    overlap.append(fields);
    target.append(overlap);
  }

  function appendLexicalTrace(trace, target) {
    [['Query terms', trace.query_terms], ['Matched terms', trace.matched_terms]].forEach(([label, terms]) => {
      const value = el('dd', '', Array.isArray(terms) ? terms.length ? terms.join(' · ') : 'None' : 'Not returned');
      value.dir = 'auto';
      target.append(el('dt', '', label), value);
    });
    target.append(el('dt', '', 'Lexical token coverage'), el('dd', 'lexical-coverage', finite(trace.coverage_ratio) && trace.coverage_ratio >= 0 && trace.coverage_ratio <= 1 ? `${(trace.coverage_ratio * 100).toFixed(1)}%` : 'Not returned'));
    if (trace.guardrails?.includes('inflection_match')) target.append(el('dd', 'coverage-explanation', 'A related word form helped select this passage. The coverage percentage excludes that extra match.'));
    if (trace.guardrails?.includes('topic_title_match')) target.append(el('dd', 'coverage-explanation', 'A complete topic title moved this passage ahead of a higher raw score.'));
    target.append(el('dd', 'coverage-explanation', 'Share of processed query terms found in the leading bilingual source, including its titles. Hybrid search normalizes Arabic and applies vocabulary rules. On abstention, coverage can describe an unselected result. It does not measure relevance.'));
  }

  function citationActionName(action, citation, context = '') {
    return `${action}: ${citation.id} · ${citation.title || 'Untitled source'}${context ? ` (${context})` : ''}`;
  }

  function setCitationAction(button, action, citation, context = '') {
    button.textContent = action;
    button.setAttribute('aria-label', citationActionName(action, citation, context));
  }

  function addCitationCopy(citation, fingerprint, actions, container, context = '') {
    const button = el('button', 'citation-copy', 'Copy citation');
    button.type = 'button';
    setCitationAction(button, 'Copy citation', citation, context);
    const feedback = el('p', 'copy-feedback');
    feedback.setAttribute('role', 'status');
    feedback.setAttribute('aria-live', 'polite');
    feedback.hidden = true;
    actions.append(button);
    container.append(feedback);
    if (citation.source_sha256 && citation.version && citation.id) {
      const verify = el('button', 'citation-copy', 'Verify source');
      verify.type = 'button';
      setCitationAction(verify, 'Verify source', citation, context);
      actions.append(verify);
      const verificationFeedback = el('p', 'verification-feedback copy-feedback');
      verificationFeedback.setAttribute('role', 'status');
      verificationFeedback.setAttribute('aria-live', 'polite');
      verificationFeedback.hidden = true;
      container.append(verificationFeedback);
      verify.addEventListener('click', async () => {
        if (verify.disabled) return;
        const restoreFocus = document.activeElement === verify;
        verify.disabled = true;
        verify.setAttribute('aria-busy', 'true');
        setCitationAction(verify, 'Verifying…', citation, context);
        verificationFeedback.dataset.state = 'pending';
        verificationFeedback.textContent = 'Checking this citation against the loaded corpus…';
        verificationFeedback.hidden = false;
        try {
          if (typeof fingerprint !== 'string' || !/^[a-fA-F0-9]{64}$/.test(fingerprint)) throw new Error('The original corpus fingerprint is missing. Run the query again.');
          const startedCorpus = state.corpusFingerprint;
          const result = await request('/api/verify-citation', { method: 'POST', body: JSON.stringify({ source_id: citation.id, version: citation.version, source_sha256: citation.source_sha256 }) });
          if (typeof result.verified !== 'boolean' || result.source_id !== citation.id || result.scope !== 'loaded_corpus_snapshot' || typeof result.corpus_fingerprint !== 'string' || !/^[a-fA-F0-9]{64}$/.test(result.corpus_fingerprint)) throw new Error('The server returned an unexpected verification result. Retry verification.');
          // A new server snapshot invalidates cached sources and reports. A late
          // verification must never roll back a more recent query's snapshot.
          if (!verify.isConnected) return;
          if (state.corpusFingerprint === startedCorpus) observeCorpus(result.corpus_fingerprint, 'verification');
          const sameSnapshot = result.corpus_fingerprint.toLowerCase() === fingerprint.toLowerCase()
            && state.corpusFingerprint?.toLowerCase() === fingerprint.toLowerCase();
          const matched = result.verified === true && sameSnapshot;
          verificationFeedback.dataset.state = matched ? 'matched' : 'mismatch';
          if (!sameSnapshot) verificationFeedback.textContent = 'The server is using a different corpus snapshot from this query. Run the query again before verifying this citation.';
          else if (matched) verificationFeedback.textContent = 'Source ID, version and content hash match this query’s loaded corpus snapshot. This checks integrity, not authenticity or answer relevance.';
          else verificationFeedback.textContent = result.reason === 'unknown_source' ? 'This source ID was not found in the loaded corpus. Run the query again.' : 'The source version or content hash does not match the loaded corpus. Run the query again.';
          setCitationAction(verify, matched ? 'Integrity matched' : 'Not verified', citation, context);
        } catch (error) {
          verificationFeedback.dataset.state = 'error';
          verificationFeedback.textContent = `Source verification failed: ${error.message}`;
          setCitationAction(verify, 'Retry verification', citation, context);
        } finally {
          verify.setAttribute('aria-busy', 'false');
          verify.disabled = false;
          if (restoreFocus && verify.isConnected && verify.getClientRects().length && document.activeElement === document.body) verify.focus({ preventScroll: true });
          if (verify.isConnected && verify.getClientRects().length) announce(verificationFeedback.textContent);
        }
      });
    }
    const citationText = `Source ID: ${citation.id || 'Not returned'}\nTitle: ${citation.title || 'Not returned'}\nVersion: ${citation.version || 'Not returned'}\nSource SHA-256: ${citation.source_sha256 || 'Not returned'}\nCorpus fingerprint: ${fingerprint || 'Not returned'}`;
    button.addEventListener('click', async () => {
      if (button.disabled) return;
      const restoreFocus = document.activeElement === button;
      button.disabled = true;
      setCitationAction(button, 'Copying…', citation, context);
      feedback.hidden = true;
      const previous = $('.citation-copy-text', container);
      if (previous) previous.remove();
      try {
        if (!navigator.clipboard?.writeText) throw new Error('Clipboard unavailable');
        await navigator.clipboard.writeText(citationText);
        feedback.textContent = 'Copied source metadata. No question text included.';
        feedback.hidden = false;
        setCitationAction(button, 'Copied', citation, context);
        announce('Copied the source ID, title, version, source hash and corpus fingerprint.');
      } catch {
        setCitationAction(button, 'Copy citation', citation, context);
        feedback.textContent = 'Clipboard access was unavailable. Select the citation below to copy it manually.';
        feedback.hidden = false;
        const manual = el('textarea', 'citation-copy-text');
        manual.value = citationText;
        manual.readOnly = true;
        manual.rows = 5;
        manual.setAttribute('aria-label', citationActionName('Source citation metadata for manual copying', citation, context));
        container.append(manual);
        const canFocus = container.isConnected && container.getClientRects().length && (document.activeElement === button || (restoreFocus && document.activeElement === document.body));
        if (canFocus) { manual.focus(); manual.select(); }
        if (container.isConnected && container.getClientRects().length) announce('Clipboard access was unavailable. Source metadata is available for manual copying.');
      } finally {
        button.disabled = false;
        if (restoreFocus && button.isConnected && button.getClientRects().length && document.activeElement === document.body) button.focus({ preventScroll: true });
      }
    });
  }

  function renderAnswer(data) {
    const content = $('#answer-content');
    content.replaceChildren();
    const answered = ['answered', 'evidence_found'].includes(data.status);
    const statusText = data.timing_notice ? 'TIMING UNCLEAR' : answered ? 'SOURCE MATCH' : data.status === 'blocked' ? 'REQUEST BLOCKED' : 'ABSTAINED';
    $('#answer-status').textContent = statusText;
    $('#answer-status').className = `small-label ${answered && !data.timing_notice ? 'success' : 'warning'}`;
    const meta = el('div', 'answer-meta');
    meta.append(el('span', '', labelFor(data.algorithm)), el('span', '', data.answer_kind === 'generated' ? 'Model-selected passage' : data.answer_kind === 'extractive' ? 'Source match · relevance not verified' : 'No source selected'));
    if (finite(data.trace?.latency_ms)) meta.append(el('span', '', time(data.trace.latency_ms)));
    content.append(meta);
    if (data.question) {
      const question = el('p', 'answer-question', data.question);
      question.dir = 'auto';
      if (/^[^a-zA-Z]*[\u0600-\u06ff]/.test(data.question)) question.lang = 'ar';
      question.setAttribute('aria-label', 'Question submitted');
      content.append(question);
    }
    appendTimingNotice(content, data);
    if (typeof data.answer === 'string' && data.answer.trim()) {
      const answer = el('p', 'answer-text', data.answer);
      answer.dir = 'auto';
      if (/^[^a-zA-Z]*[\u0600-\u06ff]/.test(data.answer)) answer.lang = 'ar';
      content.append(answer);
    } else if (!answered) {
      content.append(el('p', 'answer-text', data.status === 'blocked' ? 'This request did not pass the boundary checks.' : 'There is not enough evidence in this collection to answer.'));
    }
    if (data.related_sources?.length) appendRelated(content, data);
    else if (data.reason) {
      const reasons = { instruction_override_detected: 'The question appears to ask the system to override its instructions. Try a question about the source documents.', detail_not_covered_by_sources: 'The requested detail is not covered by these sources.', insufficient_lexical_evidence: 'The retrieved text did not meet the evidence threshold for this question.', model_found_insufficient_evidence: 'The local model did not find a source passage that supports the requested detail.' };
      const reason = el('p', 'answer-reason', reasons[data.reason] || String(data.reason).replaceAll('_', ' '));
      content.append(reason);
    }
    if (data.generation?.error) content.append(el('p', 'answer-note', `Generation was unavailable: ${data.generation.error}`));
    if (data.support_assessment === 'model_supported') content.append(el('p', 'answer-note', 'Model reports support; relevance not independently verified.'));
    if (data.answer_kind === 'generated') content.append(el('p', 'answer-note', 'The model selected a source document; the server returned its entire original language passage. A matching passage is not a guarantee that it fully answers the question.'));
    if (answered) content.append(el('p', 'answer-note', 'These are matching source excerpts, not a verified answer. Check whether they address your question.'));
    const citations = Array.isArray(data.citations) ? data.citations : [];
    const selectedId = data.generation?.selected_document_id;
    if (selectedId) {
      const selected = citations.find(citation => citation.id === selectedId);
      const selection = el('div', 'selected-source');
      selection.append(el('strong', '', 'Selected passage source'), el('span', '', `${selectedId} · ${selected?.version ? `version ${selected.version}` : 'version not returned'}${selected?.title ? ` · ${selected.title}` : ''}`));
      content.append(selection);
    }
    if (citations.length) {
      content.append(el('h4', 'citations-heading', answered ? `MATCHING PASSAGES · ${citations.length}` : `RETRIEVED CANDIDATES · ${citations.length}`));
      if (!answered) content.append(el('p', 'answer-note', 'These candidates did not provide enough support for an answer.'));
      citations.forEach((citation, index) => {
        const selected = selectedId && citation.id === selectedId;
        const card = el('article', `citation${selected ? ' selected-citation' : ''}`);
        if (selected) card.append(el('div', 'selected-citation-label', 'SELECTED PASSAGE'));
        const top = el('div', 'citation-top');
        top.append(el('span', 'citation-rank', `[${index + 1}]`), el('h5', 'citation-title', citation.title || citation.id || 'Untitled passage'));
        const score = el('span', 'citation-score', finite(citation.score) ? `score ${citation.score.toFixed(3)}` : 'score not recorded');
        score.title = 'Retrieval relevance score, not a probability of correctness.';
        top.append(score);
        const passage = el('div', 'citation-text');
        appendBidiText(passage, citation.text || 'No passage text returned.');
        const foot = el('div', 'citation-foot');
        foot.append(el('span', 'citation-id', `${citation.id || 'Unknown source'}${citation.version ? ` · version ${citation.version}` : ''}${Number.isInteger(citation.rank) ? ` · raw rank ${citation.fusion_rank ?? citation.rank}` : ''}`));
        const open = el('button', 'citation-open', 'Read source ↗');
        open.type = 'button';
        open.setAttribute('aria-label', citationActionName('Read source', citation));
        open.addEventListener('click', () => openSource(citation, data.trace?.corpus_fingerprint));
        foot.append(open);
        card.append(top, passage, foot);
        addCitationCopy(citation, data.trace?.corpus_fingerprint, foot, card);
        content.append(card);
      });
    }
  }

  function renderTrace(trace, algorithm, reason, supportAssessment, generation) {
    const target = $('#trace-details');
    target.replaceChildren();
    $('#trace-indicator').textContent = 'COMPLETE';
    $('#trace-indicator').className = 'trace-indicator finished';
    $('#method-description').textContent = algorithm === 'bm25' ? 'BM25 term-frequency baseline' : 'BM25 + character-level matching';
    if (!trace || typeof trace !== 'object') return;
    target.hidden = false;
    const rows = [['Language', trace.query_language || 'Not recorded'], ['Retrieval', time(trace.retrieval_ms)], ['Model selection', time(trace.generation_ms)], ['Total', time(trace.latency_ms)]];
    if (generation) {
      rows.push(['Model attempted', generation.attempted === true ? 'Yes' : generation.attempted === false ? 'No' : 'Not recorded'], ['Model used', generation.used === true ? 'Yes' : generation.used === false ? 'No' : 'Not recorded']);
      if (generation.model) rows.push(['Model', generation.model]);
    }
    rows.forEach(([name, value]) => {
      const row = el('div', 'trace-row');
      row.append(el('span', '', name), el('strong', '', value));
      target.append(row);
    });
    const details = el('details');
    details.append(el('summary', '', 'Inspect request trace'));
    const data = el('dl', 'trace-extra');
    [['Request ID', trace.request_id], ['Decision reason', reason], ['Support assessment', supportAssessment], ['Normalized query', trace.normalized_query], ['Corpus fingerprint', trace.corpus_fingerprint]].forEach(([key, value]) => {
      if (value) {
        const dd = el('dd', '', value);
        dd.dir = 'auto';
        data.append(el('dt', '', key), dd);
      }
    });
    appendLexicalTrace(trace, data);
    data.append(el('dt', '', 'Guardrails'));
    const guards = el('dd');
    if (Array.isArray(trace.guardrails) && trace.guardrails.length) {
      const list = el('ul', 'trace-guards');
      trace.guardrails.forEach(value => list.append(el('li', '', value)));
      guards.append(list);
    } else guards.textContent = 'No guardrail detail returned.';
    data.append(guards);
    details.append(data);
    target.append(details);
  }

  async function loadSources() {
    if (state.sourcesPromise) return state.sourcesPromise;
    const target = $('#sources-content');
    state.sourcesLoaded = false;
    target.setAttribute('aria-busy', 'true');
    $('#expand-sources').disabled = true;
    $('#sources-count').textContent = 'Loading source collection…';
    const loading = el('div', 'large-empty card');
    loading.append(el('p', '', 'Loading source documents…'));
    target.replaceChildren(loading);
    setError('#sources-error', '');
    state.sourcesPromise = (async () => {
      try {
        const data = await request('/api/documents');
        if (!record(data) || !digest(data.corpus_fingerprint) || !Array.isArray(data.documents) || data.documents.some(doc => !record(doc) || typeof doc.id !== 'string' || !doc.id || typeof doc.title !== 'string' || typeof doc.text !== 'string') || new Set(data.documents.map(doc => doc.id)).size !== data.documents.length) throw new Error('The server returned an invalid source collection.');
        if (state.corpusFingerprint && data.corpus_fingerprint !== state.corpusFingerprint) { loadStatus(); throw new Error('The source collection differs from the active corpus snapshot. Retry after the server status refreshes.'); }
        observeCorpus(data.corpus_fingerprint, 'sources');
        state.documents = data.documents;
        state.documentsFingerprint = data.corpus_fingerprint;
        state.sourcesLoaded = true;
        renderSources();
        if ($('#connection-badge').classList.contains('offline')) loadStatus();
        return true;
      } catch (error) {
        state.documents = [];
        state.documentsFingerprint = null;
        state.sourcesLoaded = false;
        setError('#sources-error', error.message);
        const retry = el('button', 'secondary-button', 'Retry loading sources');
        retry.type = 'button';
        retry.id = 'retry-sources';
        retry.onclick = () => loadSources();
        const empty = el('div', 'large-empty card');
        empty.append(el('h2', '', 'The collection is unavailable.'), el('p', '', 'Retry when the local server is ready.'), retry);
        target.replaceChildren(empty);
        $('#sources-count').textContent = 'Collection unavailable';
        return false;
      } finally {
        target.setAttribute('aria-busy', 'false');
        state.sourcesPromise = null;
      }
    })();
    return state.sourcesPromise;
  }

  function appendBidiText(target, text) {
    String(text).split(/\n\s*\n/).forEach(block => {
      if (!block.trim()) return;
      const paragraph = el('p', '', block);
      paragraph.dir = 'auto';
      if (/^[^a-zA-Z]*[\u0600-\u06ff]/.test(block)) paragraph.lang = 'ar';
      target.append(paragraph);
    });
  }

  function normalizeFilter(value) {
    return String(value || '').normalize('NFKC').toLocaleLowerCase().replace(/[\u064b-\u065f\u0670\u0640]/g, '').replace(/[أإآٱ]/g, 'ا').replace(/ى/g, 'ي');
  }

  function renderSources(openId = null) {
    const filter = normalizeFilter(state.sourceFilter);
    const documents = state.documents.filter(doc => !filter || normalizeFilter([doc.id, doc.title, doc.title_ar, doc.section, doc.text].join(' ')).includes(filter));
    const target = $('#sources-content');
    target.replaceChildren();
    $('#sources-count').textContent = `${documents.length} of ${state.documents.length} documents`;
    $('#expand-sources').disabled = !documents.length;
    $('#expand-sources').textContent = 'Expand all';
    if (!documents.length) {
      const empty = el('div', 'large-empty card');
      empty.append(el('h2', '', state.documents.length ? 'No matching documents.' : 'No documents in the collection.'), el('p', '', state.documents.length ? 'Try a shorter search, a source title, or a different spelling.' : 'Add source fixtures on the server before asking a question.'));
      target.append(empty);
      return;
    }
    documents.forEach(doc => {
      const details = el('details', 'source-document card');
      details.dataset.sourceId = String(doc.id);
      details.open = openId !== null && String(doc.id) === String(openId);
      const summary = el('summary');
      const icon = el('span', 'document-icon');
      icon.setAttribute('aria-hidden', 'true');
      icon.innerHTML = '<svg viewBox="0 0 20 20"><path d="M5 2h7l4 4v12H5zM12 2v5h4M8 10h5M8 13h5"/></svg>';
      const copy = el('div', 'source-document-copy');
      copy.append(el('h2', '', doc.title || doc.id));
      if (doc.title_ar && doc.title_ar !== doc.title) {
        const arabic = el('p', 'source-arabic-title', doc.title_ar);
        arabic.lang = 'ar';
        arabic.dir = 'rtl';
        copy.append(arabic);
      }
      const meta = el('div', 'source-meta');
      [doc.id, doc.section, doc.language, doc.version ? `v${String(doc.version).replace(/^v/, '')}` : null].filter(Boolean).forEach(value => meta.append(el('span', '', value)));
      copy.append(meta);
      const chevron = el('span', 'source-chevron', '+');
      chevron.setAttribute('aria-hidden', 'true');
      summary.append(icon, copy, chevron);
      const body = el('div', 'source-body');
      const text = el('div', 'source-text');
      appendBidiText(text, doc.text || 'No document text returned.');
      const footer = el('footer');
      footer.append(el('span', '', doc.id), el('span', '', 'SYNTHETIC FIXTURE'));
      body.append(text, footer);
      details.append(summary, body);
      details.addEventListener('toggle', syncExpandLabel);
      target.append(details);
    });
    syncExpandLabel();
  }

  function syncExpandLabel() {
    const documents = $$('.source-document');
    $('#expand-sources').textContent = documents.length && documents.every(doc => doc.open) ? 'Collapse all' : 'Expand all';
  }

  // A filter interaction replaces a pending citation jump, even on the same tab.
  $('#source-filter').addEventListener('focus', () => { state.sourceOpenRequest++; });
  $('#source-filter').addEventListener('input', event => {
    state.sourceOpenRequest++;
    state.sourceFilter = event.target.value;
    if (state.sourcesLoaded) renderSources();
  });
  $('#expand-sources').addEventListener('click', () => {
    state.sourceOpenRequest++;
    const documents = $$('.source-document');
    const expand = !documents.every(doc => doc.open);
    documents.forEach(doc => { doc.open = expand; });
    syncExpandLabel();
  });

  async function openSource(citation, fingerprint, refresh = false) {
    const sequence = ++state.sourceOpenRequest;
    const id = String(citation.id || '');
    const matches = doc => doc && doc.id === id && (!citation.version || doc.version === citation.version) && (!citation.source_sha256 || doc.source_sha256 === citation.source_sha256);
    setWorkspace('sources');
    state.sourceFilter = '';
    $('#source-filter').value = '';
    if (refresh || !state.sourcesLoaded || (fingerprint && state.documentsFingerprint !== fingerprint) || !matches(state.documents.find(doc => doc.id === id))) await loadSources();
    if (sequence !== state.sourceOpenRequest || state.workspace !== 'sources') return;
    if (!state.sourcesLoaded) {
      // Keep the transport error. Retry this citation only after a successful read.
      const retry = $('#retry-sources');
      if (retry) {
        retry.onclick = () => sequence === state.sourceOpenRequest ? openSource(citation, fingerprint) : loadSources();
        if (document.activeElement === document.body || document.activeElement === $('#tab-sources')) retry.focus();
      }
      return;
    }
    const match = state.documents.find(doc => doc.id === id);
    if ((fingerprint && state.documentsFingerprint !== fingerprint) || !matches(match)) {
      renderSources();
      setError('#sources-error', 'This citation does not match the current source ID, version, hash or corpus snapshot. Run the question again; an older source will not be opened.');
      $('#source-filter').focus({ preventScroll: true });
      return;
    }
    setError('#sources-error', '');
    renderSources(match.id);
    const details = $$('.source-document').find(doc => doc.dataset.sourceId === match.id);
    if (details) requestAnimationFrame(() => {
      if (sequence !== state.sourceOpenRequest || state.workspace !== 'sources' || !details.isConnected) return;
      $('summary', details).focus({ preventScroll: true });
      details.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'center' });
    });
  }

  async function loadEvaluation() {
    if (state.evaluationBusy) return;
    state.evaluationBusy = true;
    setError('#evaluation-error', '');
    $('#evaluation-content').setAttribute('aria-busy', 'true');
    $('#run-evaluation').disabled = true;
    try {
      const report = await request('/api/evaluation');
      validateReport(report);
      renderEvaluation(report);
      state.report = report;
      state.reportLoaded = true;
    } catch (error) {
      if (error.status === 404) state.reportLoaded = true;
      else setError('#evaluation-error', `Could not load a saved run. ${error.message}`);
    } finally {
      state.evaluationBusy = false;
      $('#evaluation-content').setAttribute('aria-busy', 'false');
      $('#run-evaluation').disabled = false;
    }
  }

  $('#run-evaluation').addEventListener('click', async () => {
    if (state.evaluationBusy) return;
    state.evaluationBusy = true;
    setError('#evaluation-error', '');
    const button = $('#run-evaluation');
    button.disabled = true;
    button.classList.add('loading');
    $('span', button).textContent = 'Running evaluation';
    $('#evaluation-content').setAttribute('aria-busy', 'true');
    announce('Running the local evaluation.');
    try {
      const report = await request('/api/evaluate', { method: 'POST', body: JSON.stringify({}) }, 90000);
      validateReport(report);
      renderEvaluation(report);
      state.report = report;
      state.reportLoaded = true;
      announce(`Evaluation complete. ${report.dataset?.cases ?? 'All'} cases evaluated for ${report.results.length} methods.`);
    } catch (error) {
      setError('#evaluation-error', error.message);
      announce('Evaluation could not finish.');
    } finally {
      state.evaluationBusy = false;
      button.disabled = false;
      button.classList.remove('loading');
      $('span', button).textContent = state.report ? 'Run again' : 'Run evaluation';
      $('#evaluation-content').setAttribute('aria-busy', 'false');
    }
  });

  $('#download-evaluation').addEventListener('click', () => {
    if (!state.report) return;
    const blob = new Blob([JSON.stringify(state.report, null, 2) + '\n'], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = el('a');
    link.href = url;
    const stamp = String(state.report.created_at || 'saved-run').replace(/[^a-zA-Z0-9_-]+/g, '-').slice(0, 80) || 'saved-run';
    link.download = `sanad-evaluation-${stamp}.json`;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    announce('The loaded synthetic evaluation JSON download has started.');
  });

  const metricDefinitions = [
    { key: 'recall_at_3', name: 'Recall@3', description: 'Questions with an expected source among the first three selected passages.', type: 'percent', foot: 'Higher is better' },
    { key: 'mrr_at_3', name: 'MRR@3', description: 'Mean reciprocal rank of the first expected source among the first three selections.', type: 'decimal', foot: 'Higher is better · maximum 1.0' },
    { key: 'abstention_accuracy', name: 'Abstention accuracy', description: 'How often the system withheld a passage when the label required it.', type: 'percent', foot: 'Higher is better' },
    { key: 'answerable_coverage', name: 'Source return rate', description: 'Questions with an expected policy that returned any source match.', type: 'percent', foot: 'Higher is better' },
    { key: 'p50_ms', name: 'Median latency', description: 'Half of requests completed within this time.', type: 'time', foot: 'Lower is better · retrieval-only fixtures' },
    { key: 'p95_ms', name: '95th-percentile latency', description: 'A view of the slower end of the same local run.', type: 'time', foot: 'Lower is better · machine-dependent' }
  ];

  function tableRegion(label) {
    const wrap = el('div', 'table-wrap');
    wrap.tabIndex = 0;
    wrap.setAttribute('role', 'region');
    wrap.setAttribute('aria-label', label);
    // Some engines focus the overflow region without scrolling it on arrows.
    wrap.addEventListener('keydown', event => {
      if (event.target !== wrap || event.defaultPrevented || event.isComposing ||
          event.altKey || event.ctrlKey || event.metaKey || event.shiftKey ||
          wrap.scrollWidth <= wrap.clientWidth) return;
      if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
      event.preventDefault();
      wrap.scrollLeft += event.key === 'ArrowLeft' ? -40 : 40;
    });
    return wrap;
  }

  function renderEvaluation(report) {
    const target = $('#evaluation-content');
    target.replaceChildren();
    const results = report.results;
    const dataset = report.dataset || {};
    if (report.challenge) renderChallenge(report.challenge, target);
    target.append(el('p', 'ablation-note', 'Arabic-aware BM25 and character-only retrieval also reach the ceiling on the bundled, authored fixtures. These headline scores do not establish an extra benefit from fusion; see the separate bundled ablation report.'));
    const meta = el('div', 'report-meta');
    const heading = el('div');
    heading.append(el('h2', '', dataset.name || 'Local evaluation'));
    const caseDescription = [finite(dataset.cases) ? `${dataset.cases} cases` : null, finite(dataset.answerable) ? `${dataset.answerable} with an expected source` : null, finite(dataset.unanswerable) ? `${dataset.unanswerable} to withhold` : null].filter(Boolean).join(' · ');
    if (caseDescription) heading.append(el('p', '', caseDescription));
    const date = report.created_at ? new Date(report.created_at) : null;
    const stamp = el('div', 'report-stamp', date && !Number.isNaN(date.getTime()) ? `Run: ${date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' })}` : 'Run timestamp unavailable');
    if (report.created_at) stamp.title = String(report.created_at);
    meta.append(heading, stamp);
    target.append(meta);
    const grid = el('div', 'metric-grid');
    metricDefinitions.forEach(metric => {
      const card = el('section', 'metric-card card');
      card.append(el('h3', '', metric.name), el('p', '', metric.description));
      const max = metric.type === 'time' ? Math.max(0, ...results.map(result => result.metrics?.[metric.key]).filter(finite)) : 1;
      results.forEach(result => {
        const value = result.metrics?.[metric.key];
        const row = el('div', 'metric-line');
        const data = el('div', 'metric-data');
        const number = el('strong');
        if (!finite(value)) number.textContent = '—';
        else if (metric.type === 'percent') { number.textContent = (value * 100).toFixed(1); number.append(el('small', '', '%')); }
        else if (metric.type === 'time') { number.textContent = value < 10 ? value.toFixed(2) : value.toFixed(1); number.append(el('small', '', 'ms')); }
        else number.textContent = value.toFixed(3);
        data.append(el('span', '', labelFor(result.algorithm)), number);
        const track = el('progress', `metric-track ${result.algorithm === 'hybrid' ? 'hybrid' : ''}`);
        track.setAttribute('aria-hidden', 'true');
        track.max = 100;
        track.value = finite(value) && max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0;
        row.append(data, track);
        card.append(row);
      });
      card.append(el('div', 'metric-foot', metric.foot));
      grid.append(card);
    });
    target.append(grid);
    const details = el('details', 'evaluation-details card');
    details.append(el('summary', '', 'Dataset, reproducibility & limits'));
    if (report.implementation_fingerprint) details.append(el('p', '', `Implementation fingerprint: ${report.implementation_fingerprint}`));
    if (report.measurement) details.append(el('p', '', report.measurement));
    if (report.corpus_fingerprint) details.append(el('p', '', `Corpus fingerprint: ${report.corpus_fingerprint}`));
    if (report.environment) details.append(el('p', '', `Run environment: ${[report.environment.platform, report.environment.machine, report.environment.python ? `Python ${report.environment.python}` : null].filter(Boolean).join(' · ')}`));
    if (dataset.fingerprint) details.append(el('p', '', `Dataset fingerprint: ${dataset.fingerprint}`));
    details.append(el('p', '', 'These are local synthetic fixtures, not held-out production data. Compare quality separately from speed, and inspect failed cases before drawing conclusions.'));
    const limitations = Array.isArray(dataset.limitations) ? dataset.limitations : dataset.limitations ? [dataset.limitations] : [];
    if (limitations.length) {
      const list = el('ul');
      limitations.forEach(value => list.append(el('li', '', value)));
      details.append(list);
    }
    target.append(details);
    const cases = el('section', 'case-section');
    const caseHeader = el('div', 'case-header');
    caseHeader.append(el('h2', '', 'Inspect every case'));
    const select = el('select');
    select.setAttribute('aria-label', 'Filter evaluation method');
    const all = el('option', '', 'All methods');
    all.value = 'all';
    select.append(all);
    results.forEach(result => {
      const option = el('option', '', labelFor(result.algorithm));
      option.value = result.algorithm;
      select.append(option);
    });
    caseHeader.append(select);
    const tableWrap = tableRegion('Evaluation cases, scroll horizontally for all columns');
    cases.append(caseHeader, tableWrap);
    target.append(cases);
    select.addEventListener('change', () => renderCases(results, select.value, tableWrap));
    renderCases(results, 'all', tableWrap);
    $('#run-evaluation span').textContent = 'Run again';
    $('#download-evaluation').disabled = false;
  }

  function renderChallenge(challenge, target) {
    const results = Array.isArray(challenge.results) ? challenge.results : [];
    if (!results.length) return;
    const warning = el('section', 'challenge-warning');
    warning.setAttribute('aria-labelledby', 'challenge-title');
    warning.append(el('div', 'eyebrow', 'DEVELOPMENT PROBES'));
    const title = el('h2', '', 'A source match is not an answer.');
    title.id = 'challenge-title';
    warning.append(title);
    const numbers = el('div', 'challenge-counts');
    results.forEach(result => {
      const entry = el('div');
      const count = el('strong', '', finite(result.unsupported_source_matches) && finite(result.unsupported_cases) ? `${result.unsupported_source_matches} / ${result.unsupported_cases}` : 'Not recorded');
      entry.append(count, el('span', '', labelFor(result.algorithm)));
      numbers.append(entry);
    });
    warning.append(numbers, el('p', '', 'These counts show how often each method selected a passage for a missing detail. Links offered only for inspection are excluded.'));
    if (challenge.note) warning.append(el('p', 'challenge-note', challenge.note));
    const details = el('details', 'challenge-details');
    details.append(el('summary', '', 'Inspect the review probes'));
    if (challenge.name) details.append(el('p', 'challenge-note', challenge.name));
    if (challenge.fingerprint) details.append(el('p', 'challenge-fingerprint', `Fingerprint: ${challenge.fingerprint}`));
    const wrap = tableRegion('Review probe results, scroll horizontally for all columns');
    const table = el('table', 'case-table');
    table.append(el('caption', 'sr-only', 'Separate review probes of source matching on supported and unsupported details.'));
    const head = el('thead');
    const header = el('tr');
    ['QUESTION', 'METHOD', 'OUTCOME', 'SELECTED IDS'].forEach(text => { const th = el('th', '', text); th.scope = 'col'; header.append(th); });
    head.append(header);
    const body = el('tbody');
    results.forEach(result => (Array.isArray(result.cases) ? result.cases : []).forEach(item => {
      const row = el('tr');
      const question = el('td', 'case-question');
      const text = el('div', '', item.question || 'No question text');
      text.dir = 'auto';
      if (/^[^a-zA-Z]*[\u0600-\u06ff]/.test(item.question || '')) text.lang = 'ar';
      question.append(text, el('small', '', [item.id, item.expectation].filter(Boolean).join(' · ')));
      const outcome = el('td');
      outcome.append(el('span', 'case-status', item.source_match ? 'Source match' : 'Withheld'), el('div', 'case-ids', item.support_assessment === 'model_supported' ? 'Model reports support; relevance not independently verified.' : item.support_assessment === 'not_assessed' ? 'Relevance not assessed' : item.support_assessment || 'Not recorded'));
      row.append(question, el('td', '', labelFor(result.algorithm)), outcome, el('td', 'case-ids', Array.isArray(item.retrieved_ids) && item.retrieved_ids.length ? item.retrieved_ids.join(', ') : 'None'));
      body.append(row);
    }));
    table.append(head, body);
    wrap.append(table);
    details.append(wrap);
    warning.append(details);
    target.append(warning);
  }

  function renderCases(results, method, target) {
    const table = el('table', 'case-table');
    const caption = el('caption', 'sr-only', 'Measured evaluation cases including expected and selected sources.');
    const head = el('thead');
    const header = el('tr');
    ['QUESTION', 'METHOD', 'RESULT', 'SOURCE IDS', 'LATENCY'].forEach(text => {
      const th = el('th', '', text);
      th.scope = 'col';
      header.append(th);
    });
    head.append(header);
    const body = el('tbody');
    let count = 0;
    results.filter(result => method === 'all' || result.algorithm === method).forEach(result => {
      (Array.isArray(result.cases) ? result.cases : []).forEach(item => {
        count++;
        const row = el('tr');
        const question = el('td', 'case-question');
        const questionText = el('div', '', item.question || 'No question text');
        questionText.dir = 'auto';
        if (item.language === 'ar') questionText.lang = 'ar';
        question.append(questionText, el('small', '', [item.id, item.language, item.should_abstain ? 'expected: abstain' : 'expected: source match'].filter(Boolean).join(' · ')));
        const methodCell = el('td', '', labelFor(result.algorithm));
        const resultCell = el('td');
        const passed = item.passed === true;
        const known = typeof item.passed === 'boolean';
        resultCell.append(el('span', `case-result ${passed ? 'pass' : 'fail'}`, known ? passed ? 'PASS' : 'FAIL' : 'UNKNOWN'), el('div', 'case-status', ({ evidence_found: 'source match', answered: 'source match', abstained: 'abstained', blocked: 'blocked' }[item.status] || item.status || 'Not recorded')));
        const sourceCell = el('td', 'case-ids');
        sourceCell.append(el('span', '', Array.isArray(item.retrieved_ids) && item.retrieved_ids.length ? item.retrieved_ids.join(', ') : 'None selected'), el('span', 'muted', `Expected: ${Array.isArray(item.expected_ids) && item.expected_ids.length ? item.expected_ids.join(', ') : 'none'}`));
        row.append(question, methodCell, resultCell, sourceCell, el('td', 'case-status', time(item.latency_ms)));
        body.append(row);
      });
    });
    table.append(caption, head, body);
    target.replaceChildren(table);
    if (!count) target.append(el('p', 'answer-note', 'This report contains no individual case records.'));
  }

  setWorkspace(window.location.hash.slice(1), false);
  loadStatus();
  loadSources();
  $('#ask-button').disabled = false;
  $('#compare-button').disabled = false;
  $('#run-evaluation').disabled = state.evaluationBusy;
  $('#client-loading').hidden = true;
})();

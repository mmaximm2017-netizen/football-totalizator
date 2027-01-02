    function toggleMonth(monthId, monthKey) {
        var content = document.getElementById('month-content-' + monthId);
        var arrow = document.getElementById('arrow-month-' + monthId);

        if (!content || !arrow) return;

        var isClosed = content.style.display === 'none' || content.style.display === '';
        document.querySelector('[aria-controls="month-content-' + monthId + '"]')?.setAttribute('aria-expanded', String(isClosed));

        if (isClosed) {
            if (!content.querySelector('.day-block')) {
                var targetUrl = new URL(window.location.href);
                targetUrl.searchParams.set('month', monthKey);
                window.location.assign(targetUrl.toString());
                return;
            }

            content.style.display = 'block';
            arrow.style.transform = 'rotate(90deg)';

            var openedDays = content.querySelectorAll('.day-content.open');
            openedDays.forEach(function(dayContent) {
                dayContent.classList.remove('open');
                document.querySelector('[aria-controls="' + dayContent.id + '"]')?.setAttribute('aria-expanded', 'false');
            });

            var dayArrows = content.querySelectorAll('[id^="arrow-day-"]');
            dayArrows.forEach(function(dayArrow) {
                dayArrow.style.transform = 'rotate(0deg)';
            });

        } else {
            content.style.display = 'none';
            arrow.style.transform = 'rotate(0deg)';
        }
    }

    function toggleDay(dayId) {
        var content = document.getElementById('day-content-' + dayId);
        var arrow = document.getElementById('arrow-day-' + dayId);

        if (!content || !arrow) return;

        document.querySelector('[aria-controls="day-content-' + dayId + '"]')?.setAttribute('aria-expanded', String(!content.classList.contains('open')));
        if (content.classList.contains('open')) {
            content.classList.remove('open');
            arrow.style.transform = 'rotate(0deg)';
        } else {
            content.classList.add('open');
            arrow.style.transform = 'rotate(90deg)';
        }
    }

function pluralizeMatch(count) {
    const num = Number(count);
    const mod10 = num % 10;
    const mod100 = num % 100;

    if (mod100 >= 11 && mod100 <= 14) {
        return num + ' матчей';
    }
    if (mod10 === 1) {
        return num + ' матч';
    }
    if (mod10 >= 2 && mod10 <= 4) {
        return num + ' матча';
    }
    return num + ' матчей';
}

document.addEventListener('DOMContentLoaded', function () {
    document.getElementById('skeleton-loader')?.classList.add('hidden');

    document.querySelectorAll('[data-match-count]').forEach(function(el) {
        const count = el.getAttribute('data-match-count');
        if (count) {
            el.textContent = pluralizeMatch(count);
        }
    });

    const track = document.querySelector('.match-days-track');
    if (track) {
        const activeDay = track.querySelector('[aria-current="page"]');
        track.scrollLeft += activeDay.getBoundingClientRect().left - track.getBoundingClientRect().left
            - (track.clientWidth - activeDay.offsetWidth) / 2;

        track.addEventListener('keydown', function (event) {
            const link = event.target.closest('a');
            if (!link || event.altKey || event.ctrlKey || event.metaKey) return;
            const next = {
                ArrowLeft: link.previousElementSibling,
                ArrowRight: link.nextElementSibling,
                Home: track.firstElementChild,
                End: track.lastElementChild
            }[event.key];
            if (next) {
                event.preventDefault();
                next.focus();
            }
        });
    } else if (document.querySelector('.home-screen[data-initial-match]')) {
        // One-time initial scroll to nearest future match selected by backend.
        (function scrollToInitialMatchOnce() {
            const initialMatchId = document.querySelector('.home-screen').dataset.initialMatch;
            const targetMatch = initialMatchId
                ? document.querySelector('[data-match-id="' + initialMatchId + '"]')
                : null;
            const openedDayContent = document.querySelector('.day-content.open');
            const target = targetMatch || (openedDayContent ? openedDayContent.closest('.day-block')?.querySelector('.day-header-v2') : null);

            if (!target) return;

            const fixedHeader = document.querySelector('.header');
            const headerOffset = fixedHeader ? fixedHeader.offsetHeight + 10 : 12;
            const targetTop = target.getBoundingClientRect().top + window.scrollY - headerOffset;

            setTimeout(function () {
                window.scrollTo({
                    top: Math.max(0, targetTop),
                    behavior: 'smooth'
                });
            }, 120);
        })();

    }

    const sheetOverlay = document.querySelector('[data-bets-sheet-overlay]');
    const sheetPanel = document.querySelector('[data-bets-sheet-panel]');

    // Some Android WebViews incorrectly use #page-transition as the containing
    // block for position: fixed descendants. Detect the actual broken layout
    // instead of relying on User-Agent strings, which wrappers may customize.
    const pageTransition = document.getElementById('page-transition');

    function neutralizeBetsSheetContainingBlock() {
        if (!pageTransition) return;

        pageTransition.style.setProperty('position', 'static', 'important');
        pageTransition.style.setProperty('transform', 'none', 'important');
        pageTransition.style.setProperty('filter', 'none', 'important');
        pageTransition.style.setProperty('perspective', 'none', 'important');
        pageTransition.style.setProperty('contain', 'none', 'important');
        pageTransition.style.setProperty('content-visibility', 'visible', 'important');
        pageTransition.style.setProperty('will-change', 'auto', 'important');
        pageTransition.style.setProperty('overflow', 'visible', 'important');
        pageTransition.style.setProperty('isolation', 'auto', 'important');
    }
    const sheetContent = document.querySelector('[data-bets-sheet-content]');
    const sheetClose = document.querySelector('[data-bets-sheet-close]');

    function syncBetsSheetBottomClearance() {
        const bottomNav = document.querySelector('.bottom-nav');

        if (!bottomNav) {
            document.documentElement.style.removeProperty('--bets-sheet-bottom-clearance');
            return;
        }

        const navRect = bottomNav.getBoundingClientRect();

        if (navRect.height <= 0) {
            document.documentElement.style.removeProperty('--bets-sheet-bottom-clearance');
            return;
        }

        const clearance = Math.max(0, window.innerHeight - navRect.top + 8);

        document.documentElement.style.setProperty(
            '--bets-sheet-bottom-clearance',
            Math.ceil(clearance) + 'px'
        );
    }

    function openBetsSheet() {
        if (!sheetOverlay || !sheetPanel) return;

        neutralizeBetsSheetContainingBlock();
        syncBetsSheetBottomClearance();

        sheetOverlay.classList.add('open');
        sheetPanel.classList.add('open');
        sheetPanel.setAttribute('aria-hidden', 'false');
        document.body.classList.add('bets-sheet-lock');
    }

    function closeBetsSheet() {
        if (!sheetOverlay || !sheetPanel) return;

        sheetOverlay.classList.remove('open');
        sheetPanel.classList.remove('open');
        sheetPanel.setAttribute('aria-hidden', 'true');
        document.body.classList.remove('bets-sheet-lock');
    }

    window.addEventListener('resize', syncBetsSheetBottomClearance);

    if (window.visualViewport) {
        window.visualViewport.addEventListener('resize', syncBetsSheetBottomClearance);
    }

    function setSheetLoading() {
        if (!sheetContent) return;

        sheetContent.innerHTML = '<div class="bets-sheet-loading">Загружаем ставки...</div>';
    }

    function compactPointsText(rawText, fallbackValue) {
        if (fallbackValue === null) return '—';

        const fallback = Number(fallbackValue);
        const match = String(rawText || '').match(/-?\d+/);
        const points = match ? Number(match[0]) : (Number.isFinite(fallback) ? fallback : 0);

        return points > 0 ? '+' + points : '0';
    }

    function parseCompactPoints(row) {
        const raw = row.getAttribute('data-points');

        if (raw === null || raw.trim() === '') return null;

        const value = Number(raw);
        return Number.isFinite(value) ? value : null;
    }

    function compactPointsClass(points) {
        if (points === null) return 'points-unavailable';
        if (points === 11) return 'points-exact-major';
        if (points === 10) return 'points-exact';
        if (points === 7 || points === 8) return 'points-difference';
        if (points === 5) return 'points-near';
        if (points === 3) return 'points-outcome';
        if (points === 2) return 'points-fallback';
        if (points === 0) return 'points-zero';
        return 'points-zero';
    }

    function applyTeamNameLengthClass(node, text) {
        const clean = (text || '').trim();

        if (clean.length >= 15) {
            node.classList.add('is-very-long-team-name');
            return true;
        }

        if (clean.length >= 11) {
            node.classList.add('is-long-team-name');
            return true;
        }

        return false;
    }

    function buildCompactBetsView(doc) {
        const page = doc.querySelector('.predictions-page');

        if (!page) return null;

        const teamNodes = Array.from(page.querySelectorAll('.team-side'));
        const teamNames = Array.from(page.querySelectorAll('.team-name')).map(function (node) {
            return node.textContent.trim();
        });
        const score = page.querySelector('.score-box')?.textContent.trim() || 'VS';
        const isFinished = page.getAttribute('data-match-finished') === '1';
        const rows = Array.from(page.querySelectorAll('.prediction-row'));
        const wrapper = document.createElement('div');
        const matchLine = document.createElement('div');
        const list = document.createElement('div');

        wrapper.className = 'bets-compact';
        matchLine.className = 'bets-compact-match';
        list.className = 'bets-compact-list';

        function buildTeamIcon(teamNode, fallbackName) {
            const icon = document.createElement('span');
            const source = teamNode?.querySelector('.team-logo-box img, .team-logo-box .flag-icon');
            icon.className = 'bets-compact-team-icon predictions-sheet__logo';
            if (source) {
                const image = source.cloneNode(true);
                image.removeAttribute('width');
                image.removeAttribute('height');
                icon.appendChild(image);
            } else {
                icon.textContent = '⚽';
                icon.setAttribute('aria-label', fallbackName || 'Команда');
            }
            return icon;
        }

        const homeIcon = buildTeamIcon(teamNodes[0], teamNames[0]);
        const awayIcon = buildTeamIcon(teamNodes[1], teamNames[1]);
        const homeName = document.createElement('span');
        const awayName = document.createElement('span');
        const vsNode = document.createElement('span');

        homeName.className = 'bets-compact-team-name predictions-sheet__name is-home';
        awayName.className = 'bets-compact-team-name predictions-sheet__name is-away';
        vsNode.className = 'bets-compact-vs predictions-sheet__vs';

        homeName.textContent = teamNames[0] || 'Участник определится';
        awayName.textContent = teamNames[1] || 'Участник определится';
        vsNode.textContent = score && score !== 'VS' ? score : '—';

        matchLine.className = 'bets-compact-match predictions-sheet__teams';

        const hasLongHomeName = applyTeamNameLengthClass(homeName, homeName.textContent);
        const hasLongAwayName = applyTeamNameLengthClass(awayName, awayName.textContent);

        if (hasLongHomeName || hasLongAwayName) {
            matchLine.classList.add('has-long-team-name');
        }

        matchLine.appendChild(homeIcon);
        matchLine.appendChild(homeName);
        matchLine.appendChild(vsNode);
        matchLine.appendChild(awayName);
        matchLine.appendChild(awayIcon);
        wrapper.appendChild(matchLine);

        if (!rows.length) {
            const empty = document.createElement('div');

            empty.className = 'bets-compact-empty';
            empty.textContent = 'Пока нет прогнозов';
            wrapper.appendChild(empty);

            return wrapper;
        }

        const rowEntries = rows.map(function (row, originalIndex) {
            return {
                row: row,
                originalIndex: originalIndex,
                points: parseCompactPoints(row),
            };
        });

        if (isFinished) {
            rowEntries.sort(function (a, b) {
                if (a.points === null && b.points === null) return a.originalIndex - b.originalIndex;
                if (a.points === null) return 1;
                if (b.points === null) return -1;
                return b.points - a.points || a.originalIndex - b.originalIndex;
            });
        }

        rowEntries.forEach(function (entry) {
            const row = entry.row;
            const name = row.querySelector('.prediction-name')?.textContent.trim() || 'Игрок';
            const prediction = row.querySelector('.prediction-score')?.textContent.trim() || '—';
            const points = compactPointsText(
                row.querySelector('.points-pill')?.textContent || '',
                entry.points
            );
            const item = document.createElement('div');
            const nameNode = document.createElement('div');
            const scoreNode = document.createElement('div');
            let pointsNode = null;

            item.className = 'bets-compact-row';
            nameNode.className = 'bets-compact-name';
            scoreNode.className = 'bets-compact-score';

            if (!isFinished) {
                item.classList.add('no-points');
            }

            if (isFinished) {
                pointsNode = document.createElement('div');

                pointsNode.className = 'bets-compact-points ' + compactPointsClass(entry.points);

                pointsNode.textContent = points;
            }

            nameNode.textContent = name;
            scoreNode.textContent = prediction;

            item.appendChild(nameNode);
            item.appendChild(scoreNode);
            if (pointsNode) {
                item.appendChild(pointsNode);
            }
            list.appendChild(item);
        });

        wrapper.appendChild(list);

        return wrapper;
    }

    async function loadBetsIntoSheet(url) {
        if (!sheetContent) {
            console.warn('Bets sheet not available');
            return;
        }

        setSheetLoading();
        openBetsSheet();

        try {
            const response = await fetch(url, {
                headers: {
                    'X-Requested-With': 'XMLHttpRequest'
                }
            });

            if (!response.ok) {
                closeBetsSheet();
                return;
            }

            const html = await response.text();
            const doc = new DOMParser().parseFromString(html, 'text/html');
            const compactView = buildCompactBetsView(doc);

            if (!compactView) {
                closeBetsSheet();
                return;
            }

            sheetContent.replaceChildren(compactView);

        } catch (error) {
            closeBetsSheet();
        }
    }

    function attachBetsSheetLink(link) {
        if (!link || link.dataset.betsSheetBound === '1') return;

        link.dataset.betsSheetBound = '1';
        link.addEventListener('click', function (event) {
            event.preventDefault();
            const url = link.dataset.betsUrl || link.href;
            loadBetsIntoSheet(url);
        });
    }

    document.querySelectorAll('[data-bets-sheet]').forEach(function (link) {
        attachBetsSheetLink(link);
    });

    // Delegated handler: ensures any dynamically-added bets links open the sheet
    document.addEventListener('click', function (e) {
        const el = e.target.closest('[data-bets-sheet]');
        if (!el) return;
        e.preventDefault();
        const url = el.dataset.betsUrl || el.href;
        loadBetsIntoSheet(url);
    });

    if (sheetOverlay) {
        sheetOverlay.addEventListener('click', closeBetsSheet);
    }

    if (sheetClose) {
        sheetClose.addEventListener('click', closeBetsSheet);
    }

    document.addEventListener('keydown', function (event) {
        if (event.key === 'Escape') {
            closeBetsSheet();
        }
    });

    function applyDeadlineClosedState(card) {
        if (!card) return;

        card.dataset.deadlineClosed = '1';
        card.classList.add('closed');

        const controls = card.querySelectorAll('.score-input-v2, .stepper-btn');
        controls.forEach(function (control) {
            control.disabled = true;
        });

        const form = card.querySelector('.predict-form-v2');
        const submitButton = form
            ? (form.querySelector('button[type="submit"]') || card.querySelector('button[type="submit"][form="' + form.id + '"]'))
            : null;
        if (submitButton) {
            submitButton.disabled = true;
            submitButton.textContent = 'Дедлайн прошёл';
        }

        if (card.dataset.finished === '1') {
            return;
        }

        const topLine = card.querySelector('.match-topline');
        if (!topLine) return;
        const rightColumn = topLine.querySelector('.topline-right');
        const deadlineRow = topLine.querySelector('.deadline-row');

        if (deadlineRow) {
            deadlineRow.style.display = 'none';
        }

        let statusPill = topLine.querySelector('.status-pill-v2');

        if (!statusPill) {
            statusPill = document.createElement('div');
            (rightColumn || topLine).appendChild(statusPill);
        }

        statusPill.className = 'status-pill-v2 status-closed';
        statusPill.textContent = '⏰ Закрыто';
    }

    function shouldShowBetsLink(card) {
        if (!card) return false;

        return card.dataset.finished === '1' || card.dataset.deadlineClosed === '1';
    }

    function formatDeadlineRemaining(ms) {
        const totalSeconds = Math.max(0, Math.floor(ms / 1000));
        const days = Math.floor(totalSeconds / 86400);
        const hours = Math.floor((totalSeconds % 86400) / 3600);
        const minutes = Math.floor((totalSeconds % 3600) / 60);
        const seconds = totalSeconds % 60;
        const hh = String(hours).padStart(2, '0');
        const mm = String(minutes).padStart(2, '0');
        const ss = String(seconds).padStart(2, '0');

        if (days > 0) {
            return days + 'д ' + hh + ':' + mm + ':' + ss;
        }

        return hh + ':' + mm + ':' + ss;
    }

    function updateDeadlineTimers() {
        const now = Date.now();

        document.querySelectorAll('[data-deadline]').forEach(function (timer) {
            const rawDeadline = timer.dataset.deadline;
            const card = timer.closest('.match-card-v2');
            const cue = card ? card.querySelector('.deadline-cue') : null;

            if (!rawDeadline) return;

            const deadlineMs = Date.parse(rawDeadline);

            if (Number.isNaN(deadlineMs)) return;

            const remaining = deadlineMs - now;

            timer.classList.remove('warning', 'danger', 'closed');
            if (card) {
                card.classList.remove('urgency-mid', 'urgency-hot');
            }

            if (card && card.dataset.deadlineClosed === '1') {
                timer.textContent = '🔒';
                timer.classList.add('closed');
                return;
            }

            if (remaining <= 0) {
                timer.textContent = '🔒';
                timer.classList.add('closed');
                applyDeadlineClosedState(card);
                return;
            }

            timer.textContent = formatDeadlineRemaining(remaining);

            if (remaining < 60 * 60 * 1000) {
                timer.classList.add('danger');
            } else if (remaining < 6 * 60 * 60 * 1000) {
                timer.classList.add('warning');
            }
        });
    }

    updateDeadlineTimers();
    setInterval(updateDeadlineTimers, 1000);

    function updateDeadlineAtmosphere() {
        document.querySelectorAll('[data-deadline]').forEach(function (timer) {
            const card = timer.closest('.match-card-v2');
            const cue = card ? card.querySelector('.deadline-cue') : null;
            if (!card || !cue) return;

            card.classList.remove('urgency-mid', 'urgency-hot');

            if (timer.classList.contains('closed')) {
                cue.textContent = '';
                return;
            }

            if (timer.classList.contains('danger')) {
                card.classList.add('urgency-hot');
                cue.textContent = 'последние минуты';
                return;
            }

            if (timer.classList.contains('warning')) {
                card.classList.add('urgency-mid');
                cue.textContent = 'скоро дедлайн';
                return;
            }

            cue.textContent = 'турнирный дедлайн';
        });
    }

    updateDeadlineAtmosphere();
    setInterval(updateDeadlineAtmosphere, 1000);

    const steppers = document.querySelectorAll('[data-stepper]');

    steppers.forEach(function (stepper) {
        const input = stepper.querySelector('.score-input-v2');
        const buttons = stepper.querySelectorAll('.stepper-btn');

        if (!input || input.disabled) return;

        buttons.forEach(function (button) {
            button.addEventListener('click', function () {
                const step = Number(button.dataset.step || 0);
                const min = Number(input.min || 0);
                const max = Number(input.max || 99);
                const current = Number(input.value || 0);
                const nextValue = Math.min(max, Math.max(min, current + step));

                input.value = nextValue;
                input.dispatchEvent(new Event('change', { bubbles: true }));
            });
        });
    });

    const receipt = document.createElement('div');
    receipt.className = 'prediction-receipt';
    receipt.setAttribute('role', 'status');
    document.body.append(receipt);
    let receiptTimer;
    const forms = document.querySelectorAll('.predict-form-v2');

    forms.forEach(function (form) {
        form.addEventListener('submit', async function (event) {
            event.preventDefault();

            const button = form.querySelector('button[type="submit"]')
                || document.querySelector('button[type="submit"][form="' + form.id + '"]');
            const card = form.closest('.match-card-v2');
            const box = form.closest('.prediction-box') || card;
            const controls = card.querySelectorAll(
                '.stepper-btn, .score-input-v2[form="' + form.id + '"], .score-input-v2:not([form])'
            );

            if (!button || !card) {
                form.submit();
                return;
            }

            if (form.dataset.saving === '1') {
                return;
            }

            form.dataset.saving = '1';
            const originalText = button.textContent;
            const homeInput = form.elements.namedItem('home_goals');
            const awayInput = form.elements.namedItem('away_goals');
            const submittedHome = homeInput ? homeInput.value : '';
            const submittedAway = awayInput ? awayInput.value : '';
            const formData = new FormData(form);

            button.disabled = true;
            button.textContent = 'Сохраняем...';
            controls.forEach(function (control) {
                control.disabled = true;
            });

            try {
                const response = await fetch(form.action, {
                    method: 'POST',
                    headers: {
                        'X-Requested-With': 'XMLHttpRequest',
                        'X-CSRF-Token': document.querySelector('meta[name="csrf-token"]')?.getAttribute('content') || ''
                    },
                    body: formData
                });

                const contentType = response.headers.get('Content-Type') || '';
                let data = null;

                if (contentType.includes('application/json')) {
                    try {
                        data = await response.json();
                    } catch (error) {
                        console.error('Prediction save returned invalid JSON:', error);
                        throw new Error('invalid-json-response');
                    }
                }

                if (!response.ok || !data || !data.ok) {
                    const serverMessage = data && data.message
                        ? data.message
                        : contentType.includes('text/html')
                            ? 'Сервер вернул некорректный ответ'
                            : 'Ошибка сервера (' + response.status + ')';
                    if (!data) {
                        console.error('Prediction save expected JSON but received:', {
                            status: response.status,
                            url: response.url,
                            contentType: contentType
                        });
                    }
                    button.textContent = serverMessage;
                    const messageText = String(serverMessage).toLowerCase();

                    if (messageText.includes('дедлайн')) {
                        applyDeadlineClosedState(card);
                    }

                    setTimeout(function () {
                        if (card.dataset.deadlineClosed === '1') {
                            applyDeadlineClosedState(card);
                        } else {
                            button.disabled = false;
                            button.textContent = originalText;
                            controls.forEach(function (control) {
                                control.disabled = false;
                            });
                        }
                        form.dataset.saving = '0';
                    }, 1200);

                    return;
                }

                const home = data.home_goals ?? submittedHome;
                const away = data.away_goals ?? submittedAway;

                syncBetsSheetBottomClearance();
                receipt.textContent = 'Прогноз сохранён · ' + home + ':' + away;
                clearTimeout(receiptTimer);
                receiptTimer = setTimeout(() => { receipt.textContent = ''; }, 2600);

                card.classList.add('predicted');
                box.classList.add('saved');

                let lock = box.querySelector('.lock-pill');

                if (!lock) {
                    const title = box.querySelector('.prediction-title');

                    if (title) {
                        lock = document.createElement('span');
                        lock.className = 'lock-pill';
                        title.appendChild(lock);
                    }
                }

                if (lock) {
                    lock.textContent = '✓ сохранён';
                }

                card.classList.add('save-success-pulse');

                let predictionText = box.querySelector('.my-prediction-v2');
                const bottomLine = box.querySelector('.match-bottomline');

                if (!predictionText && bottomLine) {
                    predictionText = document.createElement('div');
                    predictionText.className = 'my-prediction-v2';
                    bottomLine.prepend(predictionText);
                }

                if (predictionText) {
                    predictionText.innerHTML = 'Текущий прогноз: <b>' + home + ':' + away + '</b>';
                }

                let betsLink = box.querySelector('.bets-link-v2');
                const canShowBetsLink = shouldShowBetsLink(card);

                if (!canShowBetsLink && betsLink) {
                    betsLink.remove();
                    betsLink = null;
                }

                if (canShowBetsLink && !betsLink && data.match_id) {
                    if (bottomLine) {
                        betsLink = document.createElement('button');
                        betsLink.type = 'button';
                        betsLink.className = 'bets-link-v2';
                        betsLink.setAttribute('data-bets-sheet', '');
                        betsLink.setAttribute('data-bets-url', '/match/' + data.match_id + '/predictions');
                        betsLink.textContent = 'Ставки братишек';
                        bottomLine.appendChild(betsLink);
                        attachBetsSheetLink(betsLink);
                    }
                }

                button.textContent = '✓ Сохранено';

                setTimeout(function () {
                    card.classList.remove('save-success-pulse');
                    if (card.dataset.deadlineClosed === '1') {
                        applyDeadlineClosedState(card);
                        form.dataset.saving = '0';
                        return;
                    }
                    button.disabled = false;
                    button.textContent = 'Обновить';
                    controls.forEach(function (control) {
                        control.disabled = false;
                    });
                    form.dataset.saving = '0';
                }, 800);

            } catch (error) {
                console.error('Prediction save request failed:', error);
                button.textContent = error && error.message === 'invalid-json-response'
                    ? 'Сервер вернул некорректный ответ'
                    : 'Ошибка сети';

                setTimeout(function () {
                    if (card.dataset.deadlineClosed === '1') {
                        applyDeadlineClosedState(card);
                    } else {
                        button.disabled = false;
                        button.textContent = originalText;
                        controls.forEach(function (control) {
                            control.disabled = false;
                        });
                    }
                    form.dataset.saving = '0';
                }, 1200);
            }
        });
    });
});

import { useEffect, useState } from 'react';
import { ArrowDownToLine, ArrowUpRight, CalendarDays, RefreshCw } from 'lucide-react';
import { useStore } from '../../Store';
import { errorText, request } from '../../lib/api';
import { date, money, ORDER_STATES } from '../../lib/format';
import { periodLabel, reportRange } from '../../lib/adminDates';
import { Button } from '../../components/UI';

const periods = [
  ['day', 'Ngày'],
  ['week', 'Tuần'],
  ['month', 'Tháng'],
  ['year', 'Năm'],
];
function RevenueChart({ points, period }) {
  const [hovered, setHovered] = useState(null);
  const values = points.map((point) => Number(point.revenue_amount));
  const max = Math.max(1, ...values);
  const x = (i) => 55 + (i * 820) / Math.max(1, points.length - 1);
  const y = (amount) => 200 - (amount / max) * 165;
  const lines = points.map((point, i) => x(i) + ',' + y(values[i])).join(' ');
  const active = points[hovered ?? points.length - 1];
  const indices = [...new Set([0, Math.floor((points.length - 1) / 2), points.length - 1])];
  return (
    <figure className="revenue-figure">
      <svg
        viewBox="0 0 910 255"
        role="img"
        aria-label="Biểu đồ doanh thu đã thanh toán theo thời gian"
      >
        {[0, 0.5, 1].map((ratio) => (
          <g key={ratio}>
            <line
              x1="55"
              x2="875"
              y1={y(max * ratio)}
              y2={y(max * ratio)}
              stroke="#e4e7dd"
              strokeDasharray="3 5"
            />
            <text
              x="45"
              y={y(max * ratio) + 4}
              textAnchor="end"
              className="chart-label chart-y-label"
            >
              {ratio
                ? new Intl.NumberFormat('vi-VN', {
                    notation: 'compact',
                    maximumFractionDigits: 1,
                  }).format(max * ratio)
                : '0'}
            </text>
          </g>
        ))}
        <polygon points={'55,200 ' + lines + ' ' + x(points.length - 1) + ',200'} fill="#edf0e5" />
        <polyline
          points={lines}
          fill="none"
          stroke="#526441"
          strokeWidth="2.5"
          strokeLinejoin="round"
        />
        {points.map((point, i) => (
          <circle
            key={point.period_start}
            cx={x(i)}
            cy={y(values[i])}
            r={hovered === i ? 5 : 4}
            className="chart-point"
            fill="#526441"
            tabIndex={points.length <= 60 ? 0 : undefined}
            onFocus={() => setHovered(i)}
            onMouseEnter={() => setHovered(i)}
            aria-label={
              periodLabel(point.period_start, period) + ': ' + money(point.revenue_amount)
            }
          >
            <title>
              {periodLabel(point.period_start, period) + ' · ' + money(point.revenue_amount)}
            </title>
          </circle>
        ))}
        {indices.map((i) => (
          <text
            key={i}
            x={x(i)}
            y="230"
            textAnchor={i === 0 ? 'start' : i === points.length - 1 ? 'end' : 'middle'}
            className="chart-label"
          >
            {periodLabel(points[i].period_start, period)}
          </text>
        ))}
      </svg>
      <figcaption>
        <span className="chart-legend">
          <i />
          Doanh thu đã thanh toán
        </span>
        {active && (
          <span>
            {periodLabel(active.period_start, period)}
            <b>{money(active.revenue_amount)}</b>
          </span>
        )}
      </figcaption>
    </figure>
  );
}
export default function Dashboard() {
  const { session } = useStore();
  const [filters, setFilters] = useState(() => ({
    period: 'day',
    source: 'all',
    ...reportRange('day'),
  }));
  const [draft, setDraft] = useState(filters),
    [data, setData] = useState(null),
    [loading, setLoading] = useState(true),
    [error, setError] = useState(''),
    [version, setVersion] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError('');
    setData(null);
    request('/orders/admin/revenue?' + new URLSearchParams(filters), {
      token: session.token,
      signal: controller.signal,
    })
      .then(setData)
      .catch((error) => {
        if (!controller.signal.aborted) setError(errorText(error));
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [
    session.token,
    filters.period,
    filters.start_date,
    filters.end_date,
    filters.source,
    version,
  ]);
  function changePeriod(period) {
    const next = { period, source: filters.source, ...reportRange(period) };
    setFilters(next);
    setDraft(next);
  }
  function download() {
    const rows = [
      [
        'Kỳ',
        'Nguồn',
        'Tiền hàng',
        'Giảm giá',
        'Phí ship',
        'Đã thu',
        'Đã hoàn',
        'Thu ròng',
        'Đơn đã thanh toán',
      ],
      ...data.points.map((point) => [
        point.period_start,
        data.source,
        point.subtotal_amount,
        point.discount_amount,
        point.shipping_amount,
        point.revenue_amount,
        point.refund_amount,
        point.net_amount,
        point.paid_orders,
      ]),
    ];
    const url = URL.createObjectURL(
      new Blob(['\uFEFF' + rows.map((row) => row.join(',')).join('\r\n')], {
        type: 'text/csv;charset=utf-8',
      }),
    );
    const link = document.createElement('a');
    link.href = url;
    link.download =
      'doanh-thu-' + filters.source + '-' + filters.start_date + '-' + filters.end_date + '.csv';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 0);
  }
  const metrics = [
    ['Doanh thu thanh toán', data?.summary.revenue_amount, 'Sau giảm giá, từ đơn đã thanh toán'],
    ['Đơn đã thanh toán', data?.summary.paid_orders, 'Theo ngày xác nhận thanh toán'],
    ['Tiền hoàn ghi nhận', data?.summary.refund_amount, 'Theo ngày cửa hàng ghi nhận'],
    ['Thu ròng', data?.summary.net_amount, 'Tiền đã thu trừ tiền đã hoàn'],
  ];
  return (
    <section>
      <div className="section-heading console-page-title">
        <div>
          <p className="eyebrow">NHÌN LẠI NHỊP CỬA HÀNG</p>
          <h1>Tổng quan kinh doanh</h1>
          <p className="muted">Theo dõi doanh thu và những lựa chọn của khách.</p>
        </div>
        <Button variant="outline" busy={loading} onClick={() => setVersion((value) => value + 1)}>
          <RefreshCw size={15} />
          Làm mới
        </Button>
      </div>
      <div className="report-controls">
        <div className="report-periods" role="group" aria-label="Chu kỳ báo cáo">
          {periods.map(([key, label]) => (
            <button
              key={key}
              className={filters.period === key ? 'active' : ''}
              onClick={() => changePeriod(key)}
            >
              {label}
            </button>
          ))}
        </div>
        <span className="timezone-note">
          <CalendarDays size={14} />
          Giờ Việt Nam · UTC+7
        </span>
      </div>
      <form
        className="report-date-form"
        onSubmit={(event) => {
          event.preventDefault();
          setFilters({ ...draft, period: filters.period });
        }}
      >
        <label>
          Nguồn thanh toán
          <select
            aria-label="Nguồn thanh toán"
            value={draft.source}
            onChange={(event) => setDraft({ ...draft, source: event.target.value })}
          >
            <option value="all">Tất cả thử nghiệm</option>
            <option value="vnpay_sandbox">VNPAY Sandbox</option>
            <option value="mock">Mock cũ</option>
          </select>
        </label>
        <label>
          Từ ngày
          <input
            type="date"
            required
            value={draft.start_date}
            max={draft.end_date}
            onChange={(event) => setDraft({ ...draft, start_date: event.target.value })}
          />
        </label>
        <span>—</span>
        <label>
          Đến ngày
          <input
            type="date"
            required
            value={draft.end_date}
            min={draft.start_date}
            onChange={(event) => setDraft({ ...draft, end_date: event.target.value })}
          />
        </label>
        <Button variant="outline" type="submit">
          Xem báo cáo
        </Button>
        <button
          type="button"
          className="subtle-link export-report"
          disabled={!data || loading}
          onClick={download}
        >
          <ArrowDownToLine size={15} />
          Xuất CSV
        </button>
      </form>
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
      <div className="metric-grid" aria-busy={loading}>
        {metrics.map(([label, value, note], index) => (
          <article key={label} className={'metric-card metric-' + index}>
            <span>{label}</span>
            <strong>{value === undefined ? '—' : index === 1 ? value : money(value)}</strong>
            <p>{note}</p>
          </article>
        ))}
      </div>
      {data && (
        <>
          <div className="report-chart-panel">
            <div className="panel-heading">
              <div>
                <h2>
                  Doanh thu theo{' '}
                  {periods.find((item) => item[0] === filters.period)[1].toLowerCase()}
                </h2>
                <p>
                  {date(data.start_date + 'T00:00:00+07:00')} –{' '}
                  {date(data.end_date + 'T00:00:00+07:00')}
                </p>
              </div>
              <span>
                Tiền hàng trước giảm: <b>{money(data.summary.subtotal_amount)}</b>
              </span>
            </div>
            <RevenueChart points={data.points} period={filters.period} />
            {!data.summary.paid_orders && (
              <p className="chart-empty-note">
                Chưa có đơn thanh toán thành công trong khoảng ngày này.
              </p>
            )}
            <details className="report-details">
              <summary>Xem số liệu theo kỳ</summary>
              <div className="admin-table-wrap">
                <table className="admin-table">
                  <thead>
                    <tr>
                      <th>Kỳ</th>
                      <th>Tiền hàng</th>
                      <th>Giảm giá</th>
                      <th>Doanh thu</th>
                      <th>Đơn</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.points.map((point) => (
                      <tr key={point.period_start}>
                        <td>{periodLabel(point.period_start, filters.period)}</td>
                        <td>{money(point.subtotal_amount)}</td>
                        <td>{money(point.discount_amount)}</td>
                        <td>{money(point.revenue_amount)}</td>
                        <td>{point.paid_orders}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          </div>
          <div className="console-two-columns">
            <section className="console-panel">
              <div className="panel-heading">
                <h2>Đơn phát sinh trong kỳ</h2>
              </div>
              <p className="muted small-note">Nhóm theo ngày tạo đơn, khác thời điểm thanh toán.</p>
              <div className="order-status-list">
                {Object.keys(ORDER_STATES).map((state) =>
                  data.order_counts[state] ? (
                    <div key={state}>
                      <span className={'status-tag status-' + ORDER_STATES[state][1]}>
                        {ORDER_STATES[state][0]}
                      </span>
                      <b>{data.order_counts[state]}</b>
                    </div>
                  ) : null,
                )}
                {!Object.keys(data.order_counts).length && (
                  <p className="muted">Chưa có đơn mới trong khoảng ngày này.</p>
                )}
              </div>
            </section>
            <section className="console-panel">
              <div className="panel-heading">
                <h2>Đơn thanh toán gần đây</h2>
                <ArrowUpRight size={17} />
              </div>
              <div className="recent-order-list">
                {data.recent_orders.map((order) => (
                  <div key={order.id}>
                    <span>
                      <b>#{order.id.slice(0, 8).toUpperCase()}</b>
                      <small>{date(order.paid_at)}</small>
                    </span>
                    <strong>{money(order.total_amount)}</strong>
                  </div>
                ))}
                {!data.recent_orders.length && (
                  <p className="muted">Các đơn đã thanh toán sẽ xuất hiện ở đây.</p>
                )}
              </div>
            </section>
          </div>
          <p className="console-footnote">
            Số liệu thử nghiệm, gồm phí vận chuyển. Tiền hoàn được tính theo ngày ghi nhận của cửa
            hàng; chưa tính thuế và chi phí vận hành. Tuần bắt đầu vào thứ Hai.
          </p>
          {data.summary.estimated_paid_orders > 0 && (
            <p className="pending-note">
              {data.summary.estimated_paid_orders} đơn cũ chưa có ngày thanh toán riêng; báo cáo
              dùng thời điểm cập nhật cuối và đánh dấu ước tính.
            </p>
          )}
        </>
      )}
      {loading && (
        <p className="console-loading" role="status">
          Đang tổng hợp dữ liệu…
        </p>
      )}
    </section>
  );
}

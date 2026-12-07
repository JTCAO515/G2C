// Shown the moment a link is clicked, while the next page queries the database. The header stays in place
// (it belongs to the layout), so navigation responds at once instead of freezing on the old page.
export default function Loading() {
  return (
    <div className="loading" aria-busy="true" aria-label="加载中">
      <div className="skeleton" style={{ width: 160, height: 26 }} />
      <div className="skeleton" style={{ width: '70%', height: 14 }} />
      <div className="metrics">
        {Array.from({ length: 4 }, (_, i) => <div className="metric skeleton" key={i} style={{ height: 64 }} />)}
      </div>
      {Array.from({ length: 6 }, (_, i) => <div className="skeleton" key={i} style={{ height: 18, width: `${90 - i * 7}%` }} />)}
    </div>
  );
}

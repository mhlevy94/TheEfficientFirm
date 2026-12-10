/**
 * The Efficient Firm: Google Ads -> Supabase sync
 *
 * Paste into Google Ads: Tools > Bulk actions > Scripts > + New script.
 * Fill in the two values below, click Authorize, Preview once, then Save
 * and set the frequency to Daily (e.g. 6 AM).
 *
 * It sends the last 30 days of campaign stats every run, so late conversions and
 * cost corrections are picked up. It only writes ad stats: the publishable key can call
 * the sync_ads function and nothing else.
 */
var SUPABASE_URL = 'https://YOUR-PROJECT-REF.supabase.co';   // Supabase > Project Settings > API > Project URL
var SUPABASE_KEY = 'YOUR-PUBLISHABLE-KEY';   // Supabase > Project Settings > API Keys > publishable key (sb_publishable_...) or legacy anon key
var DAYS = 30;

function main() {
  var query =
    'SELECT segments.date, campaign.id, campaign.name, campaign.status, ' +
    'campaign_budget.amount_micros, metrics.impressions, metrics.clicks, ' +
    'metrics.cost_micros, metrics.conversions, metrics.conversions_value ' +
    'FROM campaign WHERE segments.date DURING LAST_30_DAYS';
  if (DAYS !== 30) {
    var end = new Date();
    var start = new Date(end.getTime() - DAYS * 86400000);
    query = query.replace('DURING LAST_30_DAYS',
      "BETWEEN '" + fmt(start) + "' AND '" + fmt(end) + "'");
  }

  var rows = [];
  var it = AdsApp.search(query);
  while (it.hasNext()) {
    var r = it.next();
    rows.push({
      day: r.segments.date,
      campaign_id: String(r.campaign.id),
      campaign: r.campaign.name,
      status: r.campaign.status,
      daily_budget: r.campaignBudget ? Number(r.campaignBudget.amountMicros || 0) / 1e6 : null,
      impressions: Number(r.metrics.impressions || 0),
      clicks: Number(r.metrics.clicks || 0),
      cost: Number(r.metrics.costMicros || 0) / 1e6,
      conversions: Number(r.metrics.conversions || 0),
      conversions_value: Number(r.metrics.conversionsValue || 0)
    });
  }

  if (!rows.length) {
    Logger.log('No campaign rows in the last ' + DAYS + ' days.');
    return;
  }

  var resp = UrlFetchApp.fetch(SUPABASE_URL + '/rest/v1/rpc/sync_ads', {
    method: 'post',
    contentType: 'application/json',
    headers: SUPABASE_KEY.indexOf('sb_') === 0
      ? { apikey: SUPABASE_KEY }                                            // new publishable key
      : { apikey: SUPABASE_KEY, Authorization: 'Bearer ' + SUPABASE_KEY },  // legacy anon JWT
    payload: JSON.stringify({ payload: rows }),
    muteHttpExceptions: true
  });
  var code = resp.getResponseCode();
  if (code >= 300) {
    throw new Error('Supabase returned ' + code + ': ' + resp.getContentText());
  }
  Logger.log('Synced ' + rows.length + ' campaign-days. Supabase says: ' + resp.getContentText());
}

function fmt(d) {
  return Utilities.formatDate(d, AdsApp.currentAccount().getTimeZone(), 'yyyy-MM-dd');
}

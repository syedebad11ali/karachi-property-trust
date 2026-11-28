/* ==================================================================
   DOCUMENT EXTRACTION ENGINE (v2)
   Pure functions only — no DOM, no fetch — so this can be unit tested
   in plain Node against real OCR/pdftotext output, separately from the
   OCR engine itself. See tests/frontend/extraction.test.js (synthetic layouts)
   and scripts/manifest-report.mjs (the real dataset: tests/fixtures/ +
   manifest.json).

   v2 adds ROLE AWARENESS. Evidence from the real dataset showed several
   document types repeat the same label ("NAME", "CNIC") for two
   different people (Seller vs Buyer, Transferor vs Transferee,
   Principal vs Attorney), which a single-field-per-label design misreads
   as an internal conflict on a perfectly valid document. v2 tracks the
   nearest preceding section header ("SELLER" / "BUYER" / etc.) and tags
   each captured value with a role, so multi-party fields stay separate
   instead of collapsing into a false conflict.
   ================================================================== */

import { maskCnic } from './resultPrivacy.js';

  var MAX_VALUE_LEN = 90;

  // Words that show up in signature-block footers ("OWNER AUTHORITY REP
  // WITNESS") right after a role word with no real separator. Without this
  // guard, a bare role label at the end of a document swallows the next
  // footer words as if they were its value. Built directly from real
  // OCR/PDF-text footers observed in the sample set.
  var ROLE_STOPWORDS = ['authority','rep','witness','officer','registrar','holder','issuing','card',
    'billing','transferor','transferee','seller','buyer','principal','attorney','lessor','lessee',
    'allottee','applicant','customer','owner','payer','tax','approving'];

  function isStopwordOnly(value){
    var words = value.toLowerCase().replace(/[^a-z\s]/g,'').trim().split(/\s+/).filter(Boolean);
    if(!words.length) return false;
    return words.every(function(w){ return ROLE_STOPWORDS.indexOf(w) !== -1; });
  }

  // ---- token scanning -------------------------------------------------
  // One pass over the text. Section headers (SELLER/BUYER/TRANSFEROR/...)
  // update `currentSection`; every following bare NAME/CNIC label is
  // tagged with that role until the next section header appears.
  var SECTION_HEADERS = {seller:'seller', buyer:'buyer', transferor:'transferor', transferee:'transferee', principal:'principal', attorney:'attorney'};

  var TOKEN_RE = /\b(?<sec>seller|buyer|transferor|transferee|principal|attorney)\b|\b(?<allottee>allottee\s*name)\b|\b(?<customer>customer\s*name)\b|\b(?<father>father\s*\/?\s*husband\s*name|father\s*name|husband\s*name)\b|\b(?<owner>owner)\b|\b(?<applicant>applicant)\b|\b(?<lessor>lessor)\b|\b(?<lessee>lessee)\b|\b(?<name>name)\b|\b(?<cnic>cnic\s*(?:no\.?|number|#|\/\s*reference)?|nic\s*(?:no\.?|number|#)?)\b|\b(?<plot>plot\s*(?:no\.?|number|#)?)\b|\b(?<survey>survey\s*(?:no\.?|number|#)?)\b|\b(?<address>(?:property\s*)?address)\b|\b(?<approvedarea>approved\s*area)\b|\b(?<size>property\s*size|plot\s*size)\b|\b(?<paymentstatus>payment\s*status)\b/gi;

  var CNIC_ROLE_SUFFIX_RE = /^\s*\(\s*(lessor|lessee|seller|buyer|principal|attorney|transferor|transferee)\s*\)/i;

  function scanTokens(text){
    var re = new RegExp(TOKEN_RE.source, 'gi');
    var tokens = [];
    var currentSection = null;
    var m;
    while((m = re.exec(text))){
      var g = m.groups, end = m.index + m[0].length, kind = null, role = null;
      if(g.sec !== undefined){ currentSection = SECTION_HEADERS[g.sec.toLowerCase()] || null; continue; }
      if(g.allottee !== undefined){ kind='name'; role='allottee'; }
      else if(g.customer !== undefined){ kind='name'; role='customer'; }
      else if(g.father !== undefined){ kind='name'; role='father'; }
      else if(g.owner !== undefined){ kind='name'; role='owner'; }
      else if(g.applicant !== undefined){ kind='name'; role='applicant'; }
      else if(g.lessor !== undefined){ kind='name'; role='lessor'; }
      else if(g.lessee !== undefined){ kind='name'; role='lessee'; }
      else if(g.name !== undefined){ kind='name'; role = currentSection || 'primary'; }
      else if(g.cnic !== undefined){
        kind='cnic'; role = currentSection || 'primary';
        var suffixMatch = text.slice(end, end+20).match(CNIC_ROLE_SUFFIX_RE);
        if(suffixMatch){ role = suffixMatch[1].toLowerCase(); end += suffixMatch[0].length; re.lastIndex = end; }
      }
      else if(g.plot !== undefined){ kind='plot'; role='primary'; }
      else if(g.survey !== undefined){ kind='survey'; role='primary'; }
      else if(g.address !== undefined){ kind='address'; role='primary'; }
      else if(g.approvedarea !== undefined){ kind='approvedArea'; role='primary'; }
      else if(g.size !== undefined){ kind='approvedArea'; role='primary'; }
      else if(g.paymentstatus !== undefined){ kind='paymentStatus'; role='primary'; }
      if(kind) tokens.push({kind:kind, role:role, start:m.index, end:end});
      if(m.index === re.lastIndex) re.lastIndex++;
    }
    return tokens;
  }

  function captureValue(text, endIdx, boundaryIdx){
    var slice = text.slice(endIdx, Math.min(boundaryIdx, text.length, endIdx + MAX_VALUE_LEN + 40));
    slice = slice.replace(/^[\s:#.\-,]+/, '');
    var nl = slice.indexOf('\n');
    if(nl !== -1) slice = slice.slice(0, nl);
    slice = slice.replace(/[\s,;:.\-]+$/, '');
    return slice.slice(0, MAX_VALUE_LEN).trim();
  }

  function rawOccurrencesByKind(text, kind){
    var tokens = scanTokens(text || '');
    var out = [];
    for(var i = 0; i < tokens.length; i++){
      if(tokens[i].kind !== kind) continue;
      var boundary = (i + 1 < tokens.length) ? tokens[i + 1].start : text.length;
      var value = captureValue(text, tokens[i].end, boundary);
      out.push({raw:value, role:tokens[i].role, index:tokens[i].start});
    }
    return out;
  }

  // ---- missing-value / placeholder handling (Phase B.1) -------------------
  // A value such as \u2014, N/A, nil, none, unknown or TBD means "no information". It must never be treated as a detected
  // value on the document, nor as a usable value on a record. (A run of zeros is NOT a placeholder: the synthetic fixtures use it.)
  var PLACEHOLDER_RE = /^(?:[-\u2010-\u2015\u2212_.\u2026?*\/\\]+|n\s*\/?\s*a|n\.\s*a\.?|nil|none|null|nan|undefined|unknown|unk|tbd|tba|pending|blank|missing|unavailable|empty|not\s+(?:available|provided|applicable|stated|known|specified|mentioned|given|disclosed|yet\s+\w+)|no\s+(?:data|record|information|info|value|name|cnic|plot|survey|address)(?:\s+\w+)?|to\s+be\s+(?:determined|decided|announced|confirmed|filled|provided|advised)|under\s+(?:review|process))$/i;
  function isMissingValue(v){
    var s = (v === null || v === undefined) ? '' : String(v);
    s = s.replace(/\s+/g,' ').replace(/^[\s:#()\[\]'\"]+|[\s:#()\[\]'\".,;]+$/g,'');
    return !s || PLACEHOLDER_RE.test(s);
  }

  // ---- per-value normalization / validation ------------------------------

  function normalizeCnicCandidate(raw){
    if(!raw || isMissingValue(raw)) return null;
    var cleaned = raw.replace(/[Oo]/g,'0').replace(/[IiLl]/g,'1').replace(/[^\d\-]/g,'');
    var digits = cleaned.replace(/-/g,'');
    if(!/^\d{13}$/.test(digits)) return null;
    return {digits:digits, display:digits.slice(0,5)+'-'+digits.slice(5,12)+'-'+digits.slice(12)};
  }

  function normalizePlotCandidate(raw){
    if(!raw || isMissingValue(raw)) return null;
    var v = raw.trim();
    if(!v || v.length > 20) return null;
    if(!/[0-9]/.test(v)) return null;
    if(/^(cnic|nic|name|owner)/i.test(v)) return null;
    if(isStopwordOnly(v)) return null;
    var display = v.replace(/\s+/g,'').toUpperCase();
    return {display:display, key:display};
  }

  function normalizeNameCandidate(raw){
    if(!raw || isMissingValue(raw)) return null;
    var v = raw.trim().replace(/\s+/g,' ');
    if(!v || v.length > 60) return null;
    if(/^(cnic|nic|plot)/i.test(v)) return null;
    if(isStopwordOnly(v)) return null;
    var letters = (v.match(/[a-zA-Z]/g) || []).length;
    if(letters < 2) return null;
    var digits = (v.match(/[0-9]/g) || []).length;
    if(digits > letters) return null;
    return {display:v, key:v.toLowerCase().replace(/[^a-z0-9]/g,'')};
  }

  function normalizeGenericCandidate(raw){
    if(!raw || isMissingValue(raw)) return null;
    var v = raw.trim().replace(/\s+/g,' ');
    if(!v) return null;
    if(isStopwordOnly(v)) return null;
    return {display:v, key:v.toLowerCase().replace(/[^a-z0-9]/g,'')};
  }

  var NORMALIZERS = {cnic:normalizeCnicCandidate, plot:normalizePlotCandidate, name:normalizeNameCandidate,
    survey:normalizeGenericCandidate, address:normalizeGenericCandidate, approvedArea:normalizeGenericCandidate,
    paymentStatus:normalizeGenericCandidate};

  function keyOf(kind, c){ return kind === 'cnic' ? c.digits : c.key; }
  function displayOf(c){ return c.display; }

  // Builds {found, value, display, conflict, values, occurrenceCount} for
  // ONE role bucket of one field kind (e.g. kind='name', role='seller').
  function buildFieldResult(kind, occurrencesForRole){
    var normalizer = NORMALIZERS[kind];
    var candidates = [];
    occurrencesForRole.forEach(function(o){ var c = normalizer(o.raw); if(c) candidates.push(c); });
    if(!candidates.length) return {found:false, value:null, display:null, conflict:false, values:[], occurrenceCount:occurrencesForRole.length};
    var byKey = {}, order = [];
    candidates.forEach(function(c){ var k = keyOf(kind,c); if(!(k in byKey)){ byKey[k]=c; order.push(k); } });
    if(order.length === 1){
      var only = byKey[order[0]];
      return {found:true, value:keyOf(kind,only), display:displayOf(only), conflict:false, values:[displayOf(only)], occurrenceCount:candidates.length};
    }
    return {found:true, value:null, display:null, conflict:true, values:order.map(function(k){ return displayOf(byKey[k]); }), occurrenceCount:candidates.length};
  }

  // Splits occurrences of a kind by role, returning {role: fieldResult}.
  function extractByRole(text, kind){
    var occ = rawOccurrencesByKind(text, kind);
    var byRole = {};
    occ.forEach(function(o){ (byRole[o.role] = byRole[o.role] || []).push(o); });
    var out = {};
    Object.keys(byRole).forEach(function(role){ out[role] = buildFieldResult(kind, byRole[role]); });
    return out;
  }

  var EMPTY_FIELD = {found:false, value:null, display:null, conflict:false, values:[], occurrenceCount:0};

  // Back-compat single-field helpers (role-agnostic — used by the plain
  // synthetic-layout tests, where there is only ever one role: 'primary').
  function pickPrimaryOrOnly(byRole, preferredRoles){
    for(var i=0;i<preferredRoles.length;i++){ if(byRole[preferredRoles[i]]) return byRole[preferredRoles[i]]; }
    var roles = Object.keys(byRole);
    if(roles.length === 1) return byRole[roles[0]];
    if(roles.length === 0) return EMPTY_FIELD;
    var allValues = [];
    roles.forEach(function(r){ if(byRole[r].found) allValues = allValues.concat(byRole[r].values); });
    return {found:allValues.length>0, value:null, display:null, conflict:false, values:allValues, occurrenceCount:allValues.length, multiRole:true};
  }
  function extractOwnerName(text){ return pickPrimaryOrOnly(extractByRole(text,'name'), ['primary','owner']); }
  function extractPlotNumber(text){ return buildFieldResult('plot', rawOccurrencesByKind(text,'plot')); }
  function extractCNIC(text){ return pickPrimaryOrOnly(extractByRole(text,'cnic'), ['primary']); }

  // ---- document type detection -------------------------------------------

  var DOC_TYPE_RULES = [
    {type:'Sale Deed', re:/\bsale\s*deed\b/i},
    {type:'Lease Deed', re:/\blease\s*deed\b/i},
    {type:'Allotment Letter', re:/\ballotment\s*(letter)?\b/i},
    {type:'Transfer Order', re:/\btransfer\s*order\b/i},
    {type:'Power of Attorney', re:/\bpower\s*of\s*attorney\b/i},
    {type:'NOC', re:/\bno\s*objection\s*certificate\b|\bnoc\b/i},
    {type:'Building Approval', re:/\bbuilding\s*approval\b|\bapproved\s*plan\b/i},
    {type:'Property Tax Document', re:/\bproperty\s*tax\b/i},
    {type:'Utility Bill', re:/\butility\b|\bk-?electric\b|\bkwsb\b|\bsui\s*gas\b|electric\s*service/i},
    {type:'CNIC', re:/\bidentity\s*card\b/i},
    {type:'Property Ownership Paper', re:/\bproperty\s*record\b|\bownership\s*paper\b/i},
    {type:'Registry Document', re:/\bregistry\b|\bregistration\s*(no|number)\b/i}
  ];

  function detectDocumentType(text){
    if(!text || !text.trim()) return {type:'Unable to Determine', confidence:'none'};
    for(var i=0;i<DOC_TYPE_RULES.length;i++){ if(DOC_TYPE_RULES[i].re.test(text)) return {type:DOC_TYPE_RULES[i].type, confidence:'keyword'}; }
    return {type:'Unable to Determine', confidence:'none'};
  }

  // ---- document-type verification profiles ---------------------------------
  // nameRole/cnicRole: which role bucket represents "the person to compare
  // against the property's owner/CNIC on file" for this document type.
  // fields: which extracted fields are meaningful checks for this type.
  var TYPE_PROFILES = {
    cnic:              {label:'CNIC',                      nameRole:'primary',    cnicRole:'primary',    fields:['name','cnic']},
    property:          {label:'Property / House Document',  nameRole:'owner',      cnicRole:'primary',    fields:['name','cnic','plot']},
    sale_deed:         {label:'Sale Deed',                  nameRole:'seller',     cnicRole:'seller',     fields:['name','cnic','plot']},
    lease_deed:        {label:'Lease Deed',                 nameRole:'lessor',     cnicRole:'lessor',     fields:['name','cnic','plot','survey']},
    allotment:         {label:'Allotment Letter',           nameRole:'allottee',   cnicRole:'primary',    fields:['name','cnic','plot']},
    transfer_order:    {label:'Transfer Order',             nameRole:'transferor', cnicRole:'transferor', fields:['name','cnic','plot']},
    noc:               {label:'NOC',                        nameRole:'applicant',  cnicRole:'primary',    fields:['name','cnic','plot']},
    poa:               {label:'Power of Attorney',          nameRole:'principal',  cnicRole:'principal',  fields:['name','cnic','plot']},
    building_approval: {label:'Building Approval',          nameRole:'owner',      cnicRole:'primary',    fields:['name','cnic','plot','approvedArea']},
    property_tax:      {label:'Property Tax Document',      nameRole:'owner',      cnicRole:'primary',    fields:['name','cnic','plot','paymentStatus']},
    utility:           {label:'Utility Bill',               nameRole:'customer',   cnicRole:'primary',    fields:['name','address']},
    other:             {label:'Other / Unknown Document',   nameRole:'primary',    cnicRole:'primary',    fields:['name','cnic','plot']}
  };

  var SUSPICIOUS_STATUS_WORDS = /overdue|does not match|discrepancy|mismatch|conflict|disputed|default/i;

  // ---- full-text parse ------------------------------------------------------
  function parseDocumentText(text, typeKey){
    var profile = TYPE_PROFILES[typeKey] || TYPE_PROFILES.other;
    var byNameRole = extractByRole(text, 'name');
    var byCnicRole = extractByRole(text, 'cnic');

    return {
      documentType: detectDocumentType(text),
      profile: profile,
      ownerName: byNameRole[profile.nameRole] || EMPTY_FIELD,
      cnic: byCnicRole[profile.cnicRole] || EMPTY_FIELD,
      plotNumber: buildFieldResult('plot', rawOccurrencesByKind(text,'plot')),
      surveyNumber: buildFieldResult('survey', rawOccurrencesByKind(text,'survey')),
      address: buildFieldResult('address', rawOccurrencesByKind(text,'address')),
      approvedArea: buildFieldResult('approvedArea', rawOccurrencesByKind(text,'approvedArea')),
      paymentStatus: buildFieldResult('paymentStatus', rawOccurrencesByKind(text,'paymentStatus')),
      allRoles: {name:byNameRole, cnic:byCnicRole},
      rawTextLength:(text||'').length
    };
  }

  // ---- property matching / comparison ---------------------------------------


  // Characters Tesseract commonly confuses. Used ONLY to tell "clearly
  // different value" apart from "differs only by a likely OCR misread"
  // (which must not be reported as a proven mismatch).
  var CONFUSION = {'0':'0','O':'0','o':'0','9':'0','D':'0','Q':'0','8':'8','B':'8','1':'1','I':'1','l':'1','|':'1','C':'C','\u20ac':'C','G':'C','5':'5','S':'5','2':'2','Z':'2'};
  function confusionKey(s){ return (s||'').toString().replace(/[^A-Za-z0-9\u20ac|]/g,'').split('').map(function(ch){ return CONFUSION[ch]||ch.toUpperCase(); }).join(''); }
  function ocrConfusable(a,b){ return a!==b && confusionKey(a)===confusionKey(b); }

  function docNormalizeKey(s){ return (s||'').toString().toLowerCase().replace(/[^a-z0-9]/g,''); }
  function editDistance(a, b){
    var prev = [], cur, i, j;
    for(j = 0; j <= b.length; j++) prev[j] = j;
    for(i = 1; i <= a.length; i++){
      cur = [i];
      for(j = 1; j <= b.length; j++) cur[j] = Math.min(prev[j] + 1, cur[j-1] + 1, prev[j-1] + (a.charAt(i-1) === b.charAt(j-1) ? 0 : 1));
      prev = cur;
    }
    return prev[b.length];
  }
  /* Under OCR, two names that differ by one character (or only by OCR-confusable characters) are not proof of a different person:
     report them as uncertain (unable to verify), never as a proven mismatch and never as a match. Applies to the OCR lane only;
     a PDF text layer is exact, so a difference there stays a mismatch. */
  function ocrNameClose(a, b){
    a = docNormalizeKey(a); b = docNormalizeKey(b);
    if(!a || !b || a === b || Math.min(a.length, b.length) < 6) return false;
    return confusionKey(a) === confusionKey(b) || editDistance(a, b) <= 1;
  }
  function fuzzyContains(hay, needle){ hay=docNormalizeKey(hay); needle=docNormalizeKey(needle); return !!needle && hay.indexOf(needle)!==-1; }

  /* Whole-token match. A record value such as "Plot 134-C, Street 12" is split on spaces/commas into tokens; the document
     value must equal one token or a run of adjacent tokens (spacing and hyphens are ignored, so "34C" still equals "34-C").
     Plain substring matching let a truncated or prefix value ("4-C", "34") match "34-C"/"134-C". */
  function tokenRuns(value){
    var toks=(value||'').toString().toLowerCase().split(/[\s,;]+/).map(function(t){ return t.replace(/[^a-z0-9]/g,''); }).filter(Boolean);
    var runs=[];
    for(var i=0;i<toks.length;i++){ var acc=''; for(var j=i;j<toks.length;j++){ acc+=toks[j]; runs.push(acc); } }
    return runs;
  }
  function boundaryContains(recordValue, docValue){ var key=docNormalizeKey(docValue); return !!key && tokenRuns(recordValue).indexOf(key)!==-1; }

  /* Candidate selection only: an OCR-confusable plot (e.g. "34-\u20ac" for "34-C") may still pick the record; compareToProperty then
     reports it as "uncertain" (never as a match) when the text came from OCR. */
  function confusableBoundary(recordValue, docValue){ var key=confusionKey(docValue); return !!key && tokenRuns(recordValue).map(confusionKey).indexOf(key)!==-1; }

  function matchProperty(extracted, properties){
    var plotKey = extracted.plotNumber.found && !extracted.plotNumber.conflict ? docNormalizeKey(extracted.plotNumber.display) : '';
    var nameKey = extracted.ownerName.found && !extracted.ownerName.conflict ? docNormalizeKey(extracted.ownerName.display) : '';
    var cnicDigits = extracted.cnic.found && !extracted.cnic.conflict ? extracted.cnic.value : '';
    var best = null, bestScore = 0;
    (properties||[]).forEach(function(p){
      var score = 0;
      var pPlot = docNormalizeKey(p.plot), pOwner = docNormalizeKey(p.owner);
      var pCnic = p.cnic ? p.cnic.replace(/[^\d]/g,'') : '';
      if(plotKey && (boundaryContains(p.plot, extracted.plotNumber.display) || confusableBoundary(p.plot, extracted.plotNumber.display))) score += 2;
      if(nameKey && pOwner === nameKey) score += 2;
      if(cnicDigits && pCnic && pCnic === cnicDigits) score += 3;
      if(score > bestScore){ bestScore = score; best = p; }
    });
    return bestScore >= 2 ? {property:best, score:bestScore} : {property:null, score:bestScore};
  }

  /* G6 D4: an address read by OCR is "close" (inconclusive, not a proven mismatch) when it differs from the record only in characters OCR commonly
     misreads, or by ONE letter. A one-character difference that involves a digit (house or block number) is a real difference, never "close". */
  function singleEditTouchesDigit(a, b){
    var i = 0; while(i < a.length && i < b.length && a[i] === b[i]) i++;
    var ca = a.slice(i), cb = b.slice(i), j = 0;
    while(j < ca.length && j < cb.length && ca[ca.length-1-j] === cb[cb.length-1-j]) j++;
    return /\d/.test(ca.slice(0, ca.length-j) + cb.slice(0, cb.length-j));
  }
  /* Case-insensitive variant of confusionKey, used by the survey and address rules only (G6 D4). confusionKey maps the upper-case letters (S, B, Z ...)
     but only o and l in lower case, so two values that differ in case are keyed differently; the older plot and name rules keep their behaviour. */
  function confusionKeyCI(s){ return (s||'').toString().replace(/[^A-Za-z0-9\u20ac|]/g,'').split('').map(function(ch){ return CONFUSION[ch]||CONFUSION[ch.toUpperCase()]||ch.toUpperCase(); }).join(''); }
  /* A survey read by OCR is "close" when it equals the record's survey after OCR-confusable characters are folded together, or (4+ characters)
     when it is a fragment of it (a truncated read). A different number is not close. */
  function ocrSurveyClose(docSurvey, recordSurvey){
    var d = confusionKeyCI(docSurvey), r = confusionKeyCI(recordSurvey);
    if(!d || !r) return false;
    return d === r || (d.length >= 4 && r.indexOf(d) !== -1);
  }
  function ocrAddressClose(docAddress, recordAddress){
    var x = docNormalizeKey(docAddress), y = docNormalizeKey(recordAddress);
    if(!x || !y || Math.min(x.length, y.length) < 10) return false;
    var cx = confusionKeyCI(x), cy = confusionKeyCI(y);
    if(cx.length >= cy.length*0.8 && (cx.indexOf(cy) !== -1 || cy.indexOf(cx) !== -1)) return true;
    return editDistance(x, y) === 1 && !singleEditTouchesDigit(x, y);
  }
  /* G6 D4: true when nothing matched exactly but the document is very close to some record (OCR-confusable CNIC, or a name within one character).
     Such a document cannot be reported as "no record matches". The check reads only what the document says and the records; it reveals nothing. */
  function ocrNearRecord(extraction, records){
    var name = extraction.ownerName.found && !extraction.ownerName.conflict ? extraction.ownerName.display : '';
    var cnic = extraction.cnic.found && !extraction.cnic.conflict ? extraction.cnic.value : '';
    return (records || []).some(function(p){
      if(name && typeof p.owner === 'string' && ocrNameClose(name, p.owner)) return true;
      var pc = p.cnic ? p.cnic.replace(/[^\d]/g, '') : '';
      return !!(cnic && pc && ocrConfusable(cnic, pc));
    });
  }

  // ---- area comparison (units) ----------------------------------------------------
  // Areas are compared in square yards. A number with no recognised unit directly after it (or a unit not listed here, e.g. marla,
  // kanal, gaz) is NOT comparable: it is never treated as a match and the field stays 'unknown' (-> unable to verify). Comparing bare
  // numbers let "1 Acre" or "500 Sq. Meters" pass against a record of "500 Sq. Yards", and "600 Sq. Yards" against "4500 Sq. Ft.".
  var AREA_UNITS = [
    {re:/^\s*sq(?:uare)?\.?\s*(?:yards?|yds?)\b/i,                            toSqYd:1},
    {re:/^\s*(?:sq(?:uare)?\.?\s*(?:feet|foot|ft)\b|sqft\b|sft\b)/i,           toSqYd:1/9},
    {re:/^\s*(?:sq(?:uare)?\.?\s*(?:meters?|metres?|mtrs?|m)\b|sqm\b)/i,        toSqYd:1.19599005},
    {re:/^\s*acres?\b/i,                                                       toSqYd:4840}
  ];
  function areaInSqYards(v){
    var s = String(v === null || v === undefined ? '' : v), m = s.match(/\d[\d,]*(?:\.\d+)?/);
    if(!m) return NaN;
    var n = parseFloat(m[0].replace(/,/g,'')), rest = s.slice(m.index + m[0].length);
    for(var i=0;i<AREA_UNITS.length;i++) if(AREA_UNITS[i].re.test(rest)) return n * AREA_UNITS[i].toSqYd;
    return NaN;
  }

  // Compares extracted fields against ONE specific property record.
  // Returns per-field match/mismatch/conflict/unknown plus a flat list of
  // plain-language mismatch reasons and self-declared-status flags.
  function compareToProperty(extracted, property, opts){
    opts = opts || {};
    var result = {name:'unknown', cnic:'unknown', plot:'unknown', survey:'unknown', address:'unknown', approvedArea:'unknown', paymentStatus:'unknown', details:{}, mismatches:[], flags:[], uncertain:[]};
    if(!property) return result;
    var profile = extracted.profile || TYPE_PROFILES.other;
    var uses = function(f){ return profile.fields.indexOf(f) !== -1; };

    /* Reasons and `details` never contain values from the record (owner, CNIC, plot, survey, address, size): a mismatch message
       must not reveal what the record holds. A record value that is missing or a placeholder cannot be compared: the field stays 'unknown'. */
    var usable = function(v){ return !isMissingValue(v); };
    if(uses('name')){
      if(extracted.ownerName.conflict){ result.name='conflict'; result.details.name={extracted:extracted.ownerName.values}; }
      else if(extracted.ownerName.found && usable(property.owner)){
        var nm = docNormalizeKey(extracted.ownerName.display)===docNormalizeKey(property.owner);
        var nUnc = !nm && opts.ocr && ocrNameClose(extracted.ownerName.display, property.owner);
        result.name = nm?'match':nUnc?'uncertain':'mismatch';
        result.details.name = {extracted:extracted.ownerName.display};
        if(nUnc) result.uncertain.push('The name read from the image is very close to, but not identical with, the name on record. OCR can misread characters, so it cannot be called a mismatch.');
        else if(!nm) result.mismatches.push('The name in the document does not match the name on record for this property.');
      }
    }
    if(uses('cnic')){
      if(extracted.cnic.conflict){ result.cnic='conflict'; }
      else if(extracted.cnic.found && usable(property.cnic) && property.cnic.replace(/[^\d]/g,'').length === 13){
        var cm = extracted.cnic.value === property.cnic.replace(/[^\d]/g,'');
        var cUnc = !cm && opts.ocr && ocrConfusable(extracted.cnic.value, property.cnic.replace(/[^\d]/g,''));
        result.cnic = cm?'match':cUnc?'uncertain':'mismatch';
        result.details.cnic = {extracted:extracted.cnic.display};
        if(cUnc) result.uncertain.push('CNIC read from the image ("'+maskCnic(extracted.cnic.value)+'") differs from the record only in characters OCR commonly misreads, so it cannot be called a mismatch.');
        else if(!cm) result.mismatches.push('CNIC in document does not match the CNIC on record for this property.');
      }
    }
    if(uses('plot')){
      if(extracted.plotNumber.conflict){ result.plot='conflict'; }
      else if(extracted.plotNumber.found && usable(property.plot)){
        var pm = boundaryContains(property.plot, extracted.plotNumber.display);
        var pUnc = !pm && opts.ocr && confusionKey(property.plot).indexOf(confusionKey(extracted.plotNumber.display))!==-1;
        result.plot = pm?'match':pUnc?'uncertain':'mismatch';
        result.details.plot = {extracted:extracted.plotNumber.display};
        if(pUnc) result.uncertain.push('Plot number read from the image ("'+extracted.plotNumber.display+'") differs from the plot on record only in characters OCR commonly misreads, so it cannot be called a mismatch.');
        else if(!pm) result.mismatches.push('Plot number in the document ("'+extracted.plotNumber.display+'") does not match the plot on record.');
      }
    }
    if(uses('survey') && usable(property.survey)){
      if(extracted.surveyNumber.conflict){ result.survey='conflict'; }
      else if(extracted.surveyNumber.found){
        var sm = boundaryContains(property.survey, extracted.surveyNumber.display);
        var sUnc = !sm && opts.ocr && ocrSurveyClose(extracted.surveyNumber.display, property.survey);   // G6 D4: the OCR-uncertain tier plot already has
        result.survey = sm?'match':sUnc?'uncertain':'mismatch';
        result.details.survey = {extracted:extracted.surveyNumber.display};
        if(sUnc) result.uncertain.push('Survey number read from the image ("'+extracted.surveyNumber.display+'") differs from the survey number on record only in characters OCR commonly misreads, so it cannot be called a mismatch.');
        else if(!sm) result.mismatches.push('Survey number in the document ("'+extracted.surveyNumber.display+'") does not match the survey number on record.');
      }
    }
    if(uses('address') && usable(property.address)){
      if(extracted.address.found){
        var exK = docNormalizeKey(extracted.address.display), rcK = docNormalizeKey(property.address);
        var am = exK.length >= rcK.length*0.8 && (exK.indexOf(rcK)!==-1 || rcK.indexOf(exK)!==-1);
        var aUnc = !am && opts.ocr && ocrAddressClose(extracted.address.display, property.address);   // G6 D4
        result.address = am?'match':aUnc?'uncertain':'mismatch';
        result.details.address = {extracted:extracted.address.display};
        if(aUnc) result.uncertain.push('The address read from the image is very close to, but not identical with, the address on record. OCR can misread characters, so it cannot be called a mismatch.');
        else if(!am) result.mismatches.push('The property address in the document does not match the address on record.');
      }
    }
    if(uses('approvedArea') && usable(property.size)){
      if(extracted.approvedArea.found){
        var recordNum = areaInSqYards(property.size), docNum = areaInSqYards(extracted.approvedArea.display);
        var comparable = isFinite(recordNum) && isFinite(docNum);   // an unreadable number, or one without a known unit, is NOT evidence of a match
        /* G6 D3: a document may legitimately approve LESS than the property size, and the PDF text layer is exact, so there "at most the size" stays a match.
           Text read by OCR is different: a lost digit turns 480 into 48 or 4, and a smaller number cannot be told from a real smaller area. Under OCR only
           an EQUAL area (after unit conversion) confirms; a smaller one is inconclusive ('uncertain'); a larger one is still a proven mismatch. */
        var areaEqual = comparable && Math.abs(docNum - recordNum) <= recordNum * 1e-9;
        var areaUnc = comparable && opts.ocr && !areaEqual && docNum < recordNum;
        var areaOk = comparable ? (opts.ocr ? areaEqual : docNum <= recordNum * (1 + 1e-9)) : false;
        result.approvedArea = !comparable ? 'unknown' : areaUnc ? 'uncertain' : (areaOk?'match':'mismatch');
        result.details.approvedArea = {extracted:extracted.approvedArea.display};
        if(areaUnc) result.uncertain.push('The approved area read from the image ("'+extracted.approvedArea.display+'") is below the property size on record. OCR can drop a digit, so a smaller number cannot be confirmed from a photographed or scanned document.');
        else if(comparable && !areaOk) result.mismatches.push('The approved area in the document ("'+extracted.approvedArea.display+'") exceeds the property size on record.');
      }
    }
    if(uses('paymentStatus') && extracted.paymentStatus.found){
      if(SUSPICIOUS_STATUS_WORDS.test(extracted.paymentStatus.display)){
        result.paymentStatus = 'flagged';
        result.mismatches.push('Payment status stated in the document ("'+extracted.paymentStatus.display+'") indicates a discrepancy with the record (the document itself reports a problem).');
      } else { result.paymentStatus = 'ok'; }
    }
    return result;
  }


  // Shared decision rules (used by domain/documentVerification.js AND scripts/manifest-report.mjs so
  // the tests exercise the exact logic the app runs).
  var FIELD_KEY = {name:'ownerName', cnic:'cnic', plot:'plotNumber', survey:'surveyNumber', address:'address', approvedArea:'approvedArea', paymentStatus:'paymentStatus'};
  var FIELD_LABEL = {name:'name', cnic:'CNIC', plot:'plot number', survey:'survey number', address:'address', approvedArea:'approved area'};

  /* Property descriptors (plot, survey, address) describe the property whatever the document type. A document type only
     REQUIRES some of them, but any that the document does state must still agree with the matched record, otherwise a
     document whose owner/CNIC/plot were swapped to another record while its survey/address still describe the original
     would be "verified" against the swapped-to record. Under OCR a disagreement on a non-required field is reported as
     uncertain (never as a proven mismatch, and never as verified). */
  var DESCRIPTORS = ['plot','survey','address'];
  function crossCheckDescriptors(extraction, property, opts){
    var out = {mismatches:[], uncertain:[]};
    var profile = extraction.profile || TYPE_PROFILES.other;
    var extra = DESCRIPTORS.filter(function(f){ return profile.fields.indexOf(f) === -1; });
    if(!extra.length || !property) return out;
    var widened = Object.assign({}, extraction, {profile: Object.assign({}, profile, {fields: extra})});
    var c = compareToProperty(widened, property, opts);
    extra.forEach(function(f){
      var shown = c.details[f] ? c.details[f].extracted : '';
      if(c[f] === 'uncertain'){   // G6 D4: an OCR-uncertain descriptor is doubt, not silence
        out.uncertain.push(FIELD_LABEL[f].charAt(0).toUpperCase()+FIELD_LABEL[f].slice(1)+' in the document ("'+shown+'") differs from the matched record only in a way OCR commonly misreads, so it cannot be confirmed. This document type does not normally require it.');
        return;
      }
      if(c[f] !== 'mismatch') return;
      var msg = FIELD_LABEL[f].charAt(0).toUpperCase()+FIELD_LABEL[f].slice(1)+' in the document ("'+shown+'") differs from the matched record, although this document type does not normally require it. The document does not describe a single consistent property.';
      if(opts && opts.ocr) out.uncertain.push(msg+' The text was read by OCR, so this is not treated as a proven mismatch.');
      else out.mismatches.push(msg);
    });
    return out;
  }

  /* Other parties named in the document (attorney, buyer, ...) are not compared with the property owner, but when such a
     party's CNIC is on record, the name given with it must be the name on record. Only a contradiction is reported: a CNIC
     that is on no record proves nothing either way. The reason never reveals whom the CNIC is registered to. */
  function crossCheckParties(extraction, records, opts){
    var out = {mismatches:[], uncertain:[]};
    var roles = extraction.allRoles || {}, names = roles.name || {}, cnics = roles.cnic || {};
    var own = (extraction.profile || {}).nameRole;
    Object.keys(names).forEach(function(role){
      if(role === own) return;                                   // the main party is compared with the matched property
      var n = names[role], c = cnics[role];
      if(!n || !n.found || n.conflict || !c || !c.found || c.conflict || !c.value) return;
      var rec = (records || []).filter(function(p){ return !isMissingValue(p.cnic) && p.cnic.replace(/[^\d]/g,'') === c.value; })[0];
      if(!rec || isMissingValue(rec.owner)) return;
      var a = docNormalizeKey(n.display), b = docNormalizeKey(rec.owner);
      if(a === b) return;
      var msg = 'The CNIC given for the '+role+' is registered on record under a different name than the name given for the '+role+'.';
      if(opts && opts.ocr && (ocrConfusable(a, b) || ocrNameClose(a, b))) out.uncertain.push(msg+' The difference may be an OCR misread, so it cannot be called a mismatch.');
      else out.mismatches.push(msg);
    });
    return out;
  }

  /* Result vocabulary (unchanged): verified | not_verified (proven contradiction) | unable_to_verify (inconclusive) |
     suspicious (the document contradicts itself). "verified" needs EVERY required field to be found AND positively
     compared with a record; missing, unreadable, uncompared or uncertain fields can never support it. */
  function decide(extraction, property, opts){
    opts = opts || {};
    var conflicts = ['ownerName','plotNumber','cnic','surveyNumber'].filter(function(f){ return extraction[f] && extraction[f].conflict; });
    if(conflicts.length) return {status:'suspicious', reasons:['The document contains more than one different value for: '+conflicts.join(', ')+'. This is an inconsistency inside the document itself.'], cmp:null};
    var profile = extraction.profile;
    var missing = profile.fields.filter(function(f){ if(f==='paymentStatus') return false; var k=FIELD_KEY[f]; return !extraction[k].found; });
    var anyFound = profile.fields.some(function(f){ return extraction[FIELD_KEY[f]].found; });
    if(!anyFound) return {status:'unable_to_verify', reasons:['No usable information could be extracted from the document.'], cmp:null};
    if(!property) return {status:'unable_to_verify', reasons:['There is no property record to compare this document with.'], cmp:null};
    var cmp = compareToProperty(extraction, property, opts);
    var extra = crossCheckDescriptors(extraction, property, opts);
    var parties = crossCheckParties(extraction, opts.records, opts);
    cmp.mismatches = cmp.mismatches.concat(extra.mismatches, parties.mismatches);
    cmp.uncertain = cmp.uncertain.concat(extra.uncertain, parties.uncertain);
    if(cmp.mismatches.length) return {status:'not_verified', reasons:cmp.mismatches, cmp:cmp};
    if(missing.length) return {status:'unable_to_verify', reasons:['Required field(s) not detected: '+missing.join(', ')+'. Verification could not be completed.'], cmp:cmp};
    var uncompared = profile.fields.filter(function(f){ return f!=='paymentStatus' && FIELD_LABEL[f] && cmp[f]==='unknown'; });
    if(uncompared.length) return {status:'unable_to_verify', reasons:['Detected in the document but could not be compared with any available record: '+uncompared.map(function(f){ return FIELD_LABEL[f]; }).join(', ')+'. Verification could not be completed.'], cmp:cmp};
    if(cmp.uncertain.length) return {status:'unable_to_verify', reasons:cmp.uncertain, cmp:cmp};
    return {status:'verified', reasons:[], cmp:cmp};
  }

  /* Picks the record a document points to (free search, as the app does: there is no property context for an uploaded file) and
     decides. Used by BOTH domain/documentVerification.js and scripts/manifest-report.mjs so the report measures what the app does.
     earlyExit = the document could not be compared with any record at all (nothing readable, or no record matches). */
  function verifyAgainstRecords(extraction, records, opts){
    var o = Object.assign({}, opts || {}, {records: records});
    var matched = matchProperty(extraction, records).property;
    var conflicts = ['ownerName','plotNumber','cnic','surveyNumber'].filter(function(f){ return extraction[f] && extraction[f].conflict; });
    if(!matched && !conflicts.length){
      var anyFound = extraction.profile.fields.some(function(f){ return extraction[FIELD_KEY[f]].found; });
      /* Matching a document to a record relies on the owner name, the CNIC and the plot. If none of them could be read (live OCR can return only an
         address, for example), nothing was compared, so "no record matches" would be missing evidence reported as a contradiction. */
      if(anyFound && !['ownerName', 'cnic', 'plotNumber'].some(function(k){ return extraction[k] && extraction[k].found; })){
        return {status:'unable_to_verify', reasons:['No name, CNIC or plot number could be read from this document, so it cannot be matched to a property. This is not a mismatch.'], cmp:null, matched:null, earlyExit:true, noMatch:false};
      }
      if(anyFound && o.ocr && ocrNearRecord(extraction, records)){   // G6 D4: close to a record, so not a proven "no match"
        return {status:'unable_to_verify', reasons:['No record matches exactly, but the document is very close to one. OCR can misread characters, so this cannot be called a mismatch.'], cmp:null, matched:null, earlyExit:true, noMatch:false, nearMiss:true};
      }
      return anyFound
        ? {status:'not_verified', reasons:['No property in the available records matches the information extracted from this document.'], cmp:null, matched:null, earlyExit:true, noMatch:true}
        : {status:'unable_to_verify', reasons:['No usable information could be read from the document.'], cmp:null, matched:null, earlyExit:true, noMatch:false};
    }
    var d = decide(extraction, matched, o);
    return {status:d.status, reasons:d.reasons, cmp:d.cmp, matched:matched, earlyExit:false, noMatch:false};
  }

  var Extraction = {
    TYPE_PROFILES: TYPE_PROFILES,
    scanTokens: scanTokens,
    extractByRole: extractByRole,
    extractOwnerName: extractOwnerName,
    extractPlotNumber: extractPlotNumber,
    extractCNIC: extractCNIC,
    detectDocumentType: detectDocumentType,
    parseDocumentText: parseDocumentText,
    matchProperty: matchProperty,
    compareToProperty: compareToProperty,
    decide: decide,
    verifyAgainstRecords: verifyAgainstRecords,
    areaInSqYards: areaInSqYards,
    docNormalizeKey: docNormalizeKey,
    isMissingValue: isMissingValue,
    _internal: {normalizeCnicCandidate:normalizeCnicCandidate, normalizePlotCandidate:normalizePlotCandidate, normalizeNameCandidate:normalizeNameCandidate, isStopwordOnly:isStopwordOnly}
  };

export default Extraction;

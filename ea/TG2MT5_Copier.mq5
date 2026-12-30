//+------------------------------------------------------------------+
//|                                               TG2MT5_Copier.mq5  |
//|  Executes Telegram signals sent by the TG2MT5 Copier desktop app |
//|                                                                  |
//|  The app writes command files into MQL5\Files\TG2MT5\inbox.      |
//|  This EA reads them on a timer, trades, and writes results into  |
//|  MQL5\Files\TG2MT5\outbox plus a heartbeat in status.txt.        |
//|                                                                  |
//|  Attach to ONE chart per terminal (any symbol / timeframe).      |
//+------------------------------------------------------------------+
#property copyright   "TG2MT5 Copier"
#property version     "1.10"
#property description "Copies Telegram signals received by the TG2MT5 Copier app."


#define EA_VERSION   "1.1.0"
#define BRIDGE_DIR   "TG2MT5"
#define INBOX_DIR    "TG2MT5\\inbox"
#define OUTBOX_DIR   "TG2MT5\\outbox"
#define STATUS_FILE  "TG2MT5\\status.txt"
#define LOCK_FILE    "TG2MT5\\ea.lock"
#define TAG          "TGC"
#define MAX_TP       5

//+------------------------------------------------------------------+
//| Minimal built-in trade helper (no #include needed, so the EA     |
//| compiles even in terminals that ship without the standard        |
//| library). Method names mirror the standard CTrade class.         |
//+------------------------------------------------------------------+
class TgTrade
  {
private:
   ulong                   m_magic;
   ulong                   m_deviation;
   ENUM_ORDER_TYPE_FILLING m_filling;
   MqlTradeResult          m_result;

   bool              Send(MqlTradeRequest &req)
     {
      ZeroMemory(m_result);
      req.magic = m_magic;
      ResetLastError();
      bool sent = OrderSend(req, m_result);
      if(!sent && m_result.retcode == 0)
         m_result.retcode = (uint)GetLastError();
      return sent && (m_result.retcode == TRADE_RETCODE_DONE ||
                      m_result.retcode == TRADE_RETCODE_PLACED ||
                      m_result.retcode == TRADE_RETCODE_DONE_PARTIAL);
     }

   bool              Open(const ENUM_ORDER_TYPE type, const double volume, const string symbol, double price,
                          const double sl, const double tp, const string comment)
     {
      MqlTradeRequest req;
      ZeroMemory(req);
      bool market = (type == ORDER_TYPE_BUY || type == ORDER_TYPE_SELL);
      if(market)
         price = (type == ORDER_TYPE_BUY) ? SymbolInfoDouble(symbol, SYMBOL_ASK) : SymbolInfoDouble(symbol, SYMBOL_BID);
      req.action       = market ? TRADE_ACTION_DEAL : TRADE_ACTION_PENDING;
      req.symbol       = symbol;
      req.volume       = volume;
      req.type         = type;
      req.price        = price;
      req.sl           = sl;
      req.tp           = tp;
      req.deviation    = m_deviation;
      req.type_filling = m_filling;
      req.type_time    = ORDER_TIME_GTC;
      req.comment      = comment;
      return Send(req);
     }

   bool              Close(const ulong ticket, const double volume)
     {
      if(!PositionSelectByTicket(ticket))
         return false;
      MqlTradeRequest req;
      ZeroMemory(req);
      string symbol = PositionGetString(POSITION_SYMBOL);
      bool isBuy = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY);
      req.action       = TRADE_ACTION_DEAL;
      req.position     = ticket;
      req.symbol       = symbol;
      req.volume       = (volume > 0) ? volume : PositionGetDouble(POSITION_VOLUME);
      req.type         = isBuy ? ORDER_TYPE_SELL : ORDER_TYPE_BUY;
      req.price        = isBuy ? SymbolInfoDouble(symbol, SYMBOL_BID) : SymbolInfoDouble(symbol, SYMBOL_ASK);
      req.deviation    = m_deviation;
      SetTypeFillingBySymbol(symbol);
      req.type_filling = m_filling;
      return Send(req);
     }

public:
                     TgTrade(void) : m_magic(0), m_deviation(30), m_filling(ORDER_FILLING_FOK) { ZeroMemory(m_result); }

   void              SetExpertMagicNumber(const ulong magic) { m_magic = magic; }
   void              SetDeviationInPoints(const ulong points) { m_deviation = points; }
   void              SetAsyncMode(const bool mode) { }

   void              SetTypeFillingBySymbol(const string symbol)
     {
      long modes = SymbolInfoInteger(symbol, SYMBOL_FILLING_MODE);
      if((modes & SYMBOL_FILLING_FOK) == SYMBOL_FILLING_FOK)
         m_filling = ORDER_FILLING_FOK;
      else if((modes & SYMBOL_FILLING_IOC) == SYMBOL_FILLING_IOC)
         m_filling = ORDER_FILLING_IOC;
      else
         m_filling = ORDER_FILLING_RETURN;
     }

   bool              Buy(const double volume, const string symbol, const double price, const double sl, const double tp, const string comment)
     { return Open(ORDER_TYPE_BUY, volume, symbol, price, sl, tp, comment); }
   bool              Sell(const double volume, const string symbol, const double price, const double sl, const double tp, const string comment)
     { return Open(ORDER_TYPE_SELL, volume, symbol, price, sl, tp, comment); }
   bool              BuyLimit(const double volume, const double price, const string symbol, const double sl, const double tp,
                              const ENUM_ORDER_TYPE_TIME type_time, const datetime expiration, const string comment)
     { return Open(ORDER_TYPE_BUY_LIMIT, volume, symbol, price, sl, tp, comment); }
   bool              SellLimit(const double volume, const double price, const string symbol, const double sl, const double tp,
                               const ENUM_ORDER_TYPE_TIME type_time, const datetime expiration, const string comment)
     { return Open(ORDER_TYPE_SELL_LIMIT, volume, symbol, price, sl, tp, comment); }
   bool              BuyStop(const double volume, const double price, const string symbol, const double sl, const double tp,
                             const ENUM_ORDER_TYPE_TIME type_time, const datetime expiration, const string comment)
     { return Open(ORDER_TYPE_BUY_STOP, volume, symbol, price, sl, tp, comment); }
   bool              SellStop(const double volume, const double price, const string symbol, const double sl, const double tp,
                              const ENUM_ORDER_TYPE_TIME type_time, const datetime expiration, const string comment)
     { return Open(ORDER_TYPE_SELL_STOP, volume, symbol, price, sl, tp, comment); }

   bool              PositionClose(const ulong ticket) { return Close(ticket, 0.0); }
   bool              PositionClosePartial(const ulong ticket, const double volume) { return Close(ticket, volume); }

   bool              PositionModify(const ulong ticket, const double sl, const double tp)
     {
      if(!PositionSelectByTicket(ticket))
         return false;
      MqlTradeRequest req;
      ZeroMemory(req);
      req.action   = TRADE_ACTION_SLTP;
      req.position = ticket;
      req.symbol   = PositionGetString(POSITION_SYMBOL);
      req.sl       = sl;
      req.tp       = tp;
      return Send(req);
     }

   bool              OrderDelete(const ulong ticket)
     {
      MqlTradeRequest req;
      ZeroMemory(req);
      req.action = TRADE_ACTION_REMOVE;
      req.order  = ticket;
      return Send(req);
     }

   bool              OrderModify(const ulong ticket, const double price, const double sl, const double tp,
                                 const ENUM_ORDER_TYPE_TIME type_time, const datetime expiration)
     {
      if(!OrderSelect(ticket))
         return false;
      MqlTradeRequest req;
      ZeroMemory(req);
      req.action     = TRADE_ACTION_MODIFY;
      req.order      = ticket;
      req.symbol     = OrderGetString(ORDER_SYMBOL);
      req.price      = price;
      req.sl         = sl;
      req.tp         = tp;
      req.type_time  = type_time;
      req.expiration = expiration;
      return Send(req);
     }

   uint              ResultRetcode(void) const { return m_result.retcode; }
   ulong             ResultOrder(void) const { return m_result.order; }

   string            ResultRetcodeDescription(void) const
     {
      switch(m_result.retcode)
        {
         case TRADE_RETCODE_REQUOTE:          return "requote";
         case TRADE_RETCODE_REJECT:           return "request rejected";
         case TRADE_RETCODE_CANCEL:           return "request canceled";
         case TRADE_RETCODE_PLACED:           return "order placed";
         case TRADE_RETCODE_DONE:             return "done";
         case TRADE_RETCODE_DONE_PARTIAL:     return "done partially";
         case TRADE_RETCODE_ERROR:            return "request processing error";
         case TRADE_RETCODE_TIMEOUT:          return "timeout";
         case TRADE_RETCODE_INVALID:          return "invalid request";
         case TRADE_RETCODE_INVALID_VOLUME:   return "invalid volume";
         case TRADE_RETCODE_INVALID_PRICE:    return "invalid price";
         case TRADE_RETCODE_INVALID_STOPS:    return "invalid SL/TP (too close to price?)";
         case TRADE_RETCODE_TRADE_DISABLED:   return "trading disabled for this symbol";
         case TRADE_RETCODE_MARKET_CLOSED:    return "market closed";
         case TRADE_RETCODE_NO_MONEY:         return "not enough money";
         case TRADE_RETCODE_PRICE_CHANGED:    return "price changed";
         case TRADE_RETCODE_PRICE_OFF:        return "no quotes";
         case TRADE_RETCODE_INVALID_EXPIRATION: return "invalid expiration";
         case TRADE_RETCODE_TOO_MANY_REQUESTS: return "too many requests";
         case TRADE_RETCODE_CLIENT_DISABLES_AT: return "Algo Trading is disabled in the terminal";
         case TRADE_RETCODE_SERVER_DISABLES_AT: return "Algo Trading is disabled by the server";
         case TRADE_RETCODE_INVALID_FILL:     return "unsupported filling mode";
         case TRADE_RETCODE_CONNECTION:       return "no connection to the trade server";
         case TRADE_RETCODE_LIMIT_ORDERS:     return "too many pending orders";
         case TRADE_RETCODE_LIMIT_VOLUME:     return "volume limit reached";
         case TRADE_RETCODE_LIMIT_POSITIONS:  return "too many open positions";
         case 10044:                          return "only closing is allowed";
         case 10045:                          return "FIFO rule: close older positions first";
         case 10046:                          return "hedging is not allowed on this account";
        }
      return "error " + IntegerToString(m_result.retcode);
     }
  };

//--- enums (the comment after each value is what MT5 shows in the inputs dialog)
enum ENUM_DIRECTION_FILTER
  {
   DIRF_ALL  = 0, // Open all
   DIRF_BUY  = 1, // Buy only
   DIRF_SELL = 2  // Sell only
  };
enum ENUM_OPEN_MODE
  {
   OPEN_BY_SIGNAL = 0, // Based on signal (market + pending layers)
   OPEN_MARKET    = 1  // Market orders only
  };
enum ENUM_SL_MODE
  {
   SLM_SIGNAL = 0, // Use signal's SL
   SLM_FIXED  = 1, // Use fixed SL pips
   SLM_NONE   = 2  // Open without SL
  };
enum ENUM_NO_SL_MODE
  {
   NOSL_OPEN  = 0, // Open without SL
   NOSL_FIXED = 1, // Use fixed SL pips
   NOSL_SKIP  = 2  // Skip signal
  };
enum ENUM_TP_MODE
  {
   TPM_SPLIT  = 0, // One order per TP (per layer)
   TPM_SINGLE = 1  // One order per layer with a single TP
  };
enum ENUM_NO_TP_MODE
  {
   NOTP_FIXED = 0, // Use fixed pip TPs
   NOTP_NONE  = 1  // Open without TP
  };
enum ENUM_LOT_MODE
  {
   LOTM_FIXED = 0, // Fixed lots per order
   LOTM_RISK  = 1  // Risk % per signal (split over all orders)
  };
enum ENUM_MONEY_REF
  {
   MREF_BALANCE = 0, // Account balance
   MREF_EQUITY  = 1  // Account equity
  };
enum ENUM_TPHIT_ACTION
  {
   TPHIT_NONE    = 0, // No action
   TPHIT_BE      = 1, // Move SL to breakeven
   TPHIT_PREV_TP = 2  // Move SL to previous TP (TP1 hit = breakeven)
  };

//--- inputs
input group "===== Trading Options ====="
input ENUM_DIRECTION_FILTER InpDirection        = DIRF_ALL;       // Buy/Sell
input ENUM_OPEN_MODE        InpOpenMode         = OPEN_BY_SIGNAL; // Open mode
input int                   InpMaxOpenSignals   = -1;             // Max open signals at once (-1 = no limit)
input double                InpDeviationPips    = 10.0;           // Price range around entry for market order (pips)
input int                   InpPendingExpiryHrs = 12;             // Delete unfilled layers after (hours, 0 = never)
input int                   InpMaxSignalAgeSec  = 300;            // Reject OPEN commands older than (seconds)

// NOTE: when "Set lots, layers and TPs here" is ticked in the desktop app, the app's values
// replace: entry layers, TP mode, TP1-5 open, Hold TP, lot sizing mode, risk % and lots per TP.
input group "===== Entry Layers ====="
input int                   InpLayers           = 5;              // Entry layers per signal
input double                InpLayerStepPips    = 20.0;           // Layer spacing if the signal has no zone (pips)

input group "===== Symbol Options ====="
input string                InpPrefix           = "";             // Symbol prefix
input string                InpSuffix           = "";             // Symbol suffix (auto-detected if empty)
input string                InpSymbolMap        = "";             // Symbol map, e.g. XAUUSD=GOLD;US30=DJ30
input string                InpAllowedSymbols   = "";             // Allowed symbols (empty = all), e.g. XAUUSD,EURUSD

input group "===== SL Options ====="
input ENUM_SL_MODE          InpSlMode           = SLM_SIGNAL;     // Signals with SL
input ENUM_NO_SL_MODE       InpNoSlMode         = NOSL_FIXED;     // Signals with no SL
input double                InpFixedSlPips      = 50.0;           // Fixed SL (pips)

input group "===== TP Options ====="
input ENUM_TP_MODE          InpTpMode           = TPM_SPLIT;      // Signal TP mode
input int                   InpSingleTp         = 1;              // [Single] TP number to use (0 = last)
input bool                  InpUseTp1           = true;           // TP1 open?
input bool                  InpUseTp2           = true;           // TP2 open?
input bool                  InpUseTp3           = true;           // TP3 open?
input bool                  InpUseTp4           = false;          // TP4 open?
input bool                  InpUseTp5           = false;          // TP5 open?
input bool                  InpOpenHoldTp       = false;          // Open order for "Hold/Open" TP (no TP)
input ENUM_NO_TP_MODE       InpNoTpMode         = NOTP_FIXED;     // Signals with no TPs
input double                InpFixedTp1Pips     = 30.0;           // Fixed TP1 (pips)
input double                InpFixedTp2Pips     = 60.0;           // Fixed TP2 (pips, 0 = off)
input double                InpFixedTp3Pips     = 0.0;            // Fixed TP3 (pips, 0 = off)

input group "===== Lot Size ====="
input ENUM_LOT_MODE         InpLotMode          = LOTM_FIXED;     // Lot sizing mode
input ENUM_MONEY_REF        InpMoneyRef         = MREF_EQUITY;    // [Risk] Money reference
input double                InpRiskPercent      = 1.0;            // [Risk] Total risk % per signal
input double                InpLotTp1           = 0.01;           // [Fixed] Lots per TP1 order
input double                InpLotTp2           = 0.01;           // [Fixed] Lots per TP2 order
input double                InpLotTp3           = 0.01;           // [Fixed] Lots per TP3 order
input double                InpLotTp4           = 0.01;           // [Fixed] Lots per TP4 order
input double                InpLotTp5           = 0.01;           // [Fixed] Lots per TP5 / no-TP order
input double                InpMaxLot           = 4.0;            // Max lot per order
input double                InpMinLot           = 0.01;           // Min lot per order

input group "===== Duplicate Signals ====="
input bool                  InpCheckDuplicates  = true;           // Ignore same symbol & direction ...
input int                   InpDuplicateMinutes = 10;             // ... within (minutes)

input group "===== Signal Updates (from Telegram) ====="
input bool                  InpFollowClose      = true;           // Follow close / "SL hit" messages
input bool                  InpFollowPartial    = true;           // Follow partial close (e.g. "close 20%")
input double                InpPartialOverride  = 0.0;            // Partial close % override (0 = use message)
input bool                  InpFollowBreakeven  = true;           // Follow breakeven messages
input double                InpBreakevenPips    = 1.0;            // Breakeven offset (pips, locks small profit)
input bool                  InpFollowModify     = true;           // Follow SL/TP modify messages and edits
input bool                  InpDeletePendingOnUpdate = true;      // Delete unfilled layers on partial close / BE
input bool                  InpFollowLayer      = false;          // Follow "layer" messages (add 1 market order)
input double                InpLayerLotMult     = 1.0;            // Layer lot multiplier

input group "===== TP Hit Events (in MT5) ====="
input ENUM_TPHIT_ACTION     InpOnTp1Hit         = TPHIT_NONE;     // When a TP1 order closes, move SL to
input ENUM_TPHIT_ACTION     InpOnTp2Hit         = TPHIT_NONE;     // When a TP2 order closes, move SL to
input ENUM_TPHIT_ACTION     InpOnTp3Hit         = TPHIT_NONE;     // When a TP3 order closes, move SL to
input bool                  InpDeletePendingOnTp = true;          // Delete unfilled layers when any TP is hit

input group "===== Trailing SL ====="
input bool                  InpUseTrailing      = false;          // Use trailing SL?
input double                InpTrailStartPips   = 30.0;           // Start trailing after profit (pips)
input double                InpTrailDistPips    = 20.0;           // Trailing distance (pips)
input double                InpTrailStepPips    = 5.0;            // Trailing step (pips)

input group "===== Account Risk ====="
input int                   InpAutoCloseLosingHrs = 0;            // Close losing trades older than (hours, 0 = off)

input group "===== Advanced ====="
input long                  InpMagic            = 78626;          // Magic number
input int                   InpSlippagePoints   = 30;             // Slippage (points)
input double                InpPipSize          = 0.0;            // Pip size override (0 = auto; gold = 0.1)
input int                   InpTimerMs          = 250;            // Check for commands every (ms)

//--- planned order
struct PlannedOrder
  {
   double            entry;
   bool              market;
   bool              stop;
   double            sl;
   double            tp;
   int               tpIdx;
   int               layer;
   double            lots;
  };

//--- globals
TgTrade  g_trade;
string   g_keys[];
string   g_vals[];
string   g_log[];
datetime g_lastBeat = 0;
bool     g_warnedTrade = false;
int      g_waiting = 0;        // command files seen in the inbox at the last scan
int      g_processed = 0;      // commands executed since the EA started
string   g_lastResult = "";    // short result of the last command
string   g_done[];             // names of commands already executed (never run twice)
int      g_lock = INVALID_HANDLE;  // held open while this copy of the EA is the active one
datetime g_lastLockTry = 0;

//--- trade settings of the OPEN command being executed (EA inputs, or sent by the app)
bool     g_managed = false;    // true = settings came from the app
int      g_layers = 1;
bool     g_splitTp = true;
bool     g_useTp[MAX_TP];
bool     g_holdTp = false;
bool     g_riskLots = false;
double   g_riskPercent = 0.0;
double   g_lots[MAX_TP];

bool AlreadyDone(const string name)
  {
   for(int i = ArraySize(g_done) - 1; i >= 0; i--)
      if(g_done[i] == name)
         return true;
   return false;
  }

void MarkDone(const string name)
  {
   int n = ArraySize(g_done);
   if(n >= 500)
     {
      for(int i = 1; i < n; i++)
         g_done[i - 1] = g_done[i];
      n--;
     }
   ArrayResize(g_done, n + 1);
   g_done[n] = name;
  }

//+------------------------------------------------------------------+
//| helpers: logging, strings                                        |
//+------------------------------------------------------------------+
void Log(const string msg)
  {
   Print(msg);
   int n = ArraySize(g_log);
   ArrayResize(g_log, n + 1);
   g_log[n] = msg;
  }

string Trim(string s)
  {
   StringTrimLeft(s);
   StringTrimRight(s);
   return s;
  }

string Upper(string s)
  {
   StringToUpper(s);
   return s;
  }

void SortStrings(string &arr[])
  {
   int n = ArraySize(arr);
   for(int i = 1; i < n; i++)
     {
      string key = arr[i];
      int j = i - 1;
      while(j >= 0 && StringCompare(arr[j], key) > 0)
        {
         arr[j + 1] = arr[j];
         j--;
        }
      arr[j + 1] = key;
     }
  }

//+------------------------------------------------------------------+
//| command file parsing (key=value lines)                           |
//+------------------------------------------------------------------+
bool LoadCommand(const string path)
  {
   ArrayResize(g_keys, 0);
   ArrayResize(g_vals, 0);
   int h = FileOpen(path, FILE_READ | FILE_TXT | FILE_ANSI | FILE_SHARE_READ);
   if(h == INVALID_HANDLE)
      return false;
   while(!FileIsEnding(h))
     {
      string line = FileReadString(h);
      int p = StringFind(line, "=");
      if(p <= 0)
         continue;
      int n = ArraySize(g_keys);
      ArrayResize(g_keys, n + 1);
      ArrayResize(g_vals, n + 1);
      g_keys[n] = Trim(StringSubstr(line, 0, p));
      g_vals[n] = Trim(StringSubstr(line, p + 1));
     }
   FileClose(h);
   return ArraySize(g_keys) > 0;
  }

string Arg(const string key, const string def = "")
  {
   for(int i = 0; i < ArraySize(g_keys); i++)
      if(g_keys[i] == key)
         return g_vals[i];
   return def;
  }

double ArgD(const string key, const double def = 0.0)
  {
   string v = Arg(key, "");
   if(v == "")
      return def;
   return StringToDouble(v);
  }

long ArgL(const string key, const long def = 0)
  {
   string v = Arg(key, "");
   if(v == "")
      return def;
   return StringToInteger(v);
  }

bool ArgFlag(const string key)
  {
   return Arg(key, "0") == "1";
  }

//+------------------------------------------------------------------+
//| trade settings: EA inputs, or the values sent by the app         |
//+------------------------------------------------------------------+
bool LoadTradeSettings(const bool fromApp)
  {
   g_managed     = fromApp;
   g_layers      = InpLayers;
   g_splitTp     = (InpTpMode == TPM_SPLIT);
   g_useTp[0]    = InpUseTp1;
   g_useTp[1]    = InpUseTp2;
   g_useTp[2]    = InpUseTp3;
   g_useTp[3]    = InpUseTp4;
   g_useTp[4]    = InpUseTp5;
   g_holdTp      = InpOpenHoldTp;
   g_riskLots    = (InpLotMode == LOTM_RISK);
   g_riskPercent = InpRiskPercent;
   g_lots[0]     = InpLotTp1;
   g_lots[1]     = InpLotTp2;
   g_lots[2]     = InpLotTp3;
   g_lots[3]     = InpLotTp4;
   g_lots[4]     = InpLotTp5;
   if(!fromApp)
      return true;

   // Never guess: a missing or odd value rejects the signal instead of trading the wrong size.
   int layers = (int)ArgL("set_layers", 0);
   string mode = Arg("set_lot_mode");
   string tpList = Arg("set_tps");
   double lot = ArgD("set_lot", 0.0);
   double risk = ArgD("set_risk", 0.0);
   if(layers < 1 || layers > 20 || lot <= 0 || tpList == "" || (mode != "FIXED" && mode != "RISK") ||
      (mode == "RISK" && (risk <= 0 || risk > 100)))
      return false;
   g_layers      = layers;
   g_splitTp     = true;
   g_holdTp      = ArgFlag("set_hold");
   g_riskLots    = (mode == "RISK");
   g_riskPercent = risk;
   for(int k = 0; k < MAX_TP; k++)
     {
      g_useTp[k] = (StringFind(tpList, IntegerToString(k + 1)) >= 0);
      g_lots[k]  = lot;
     }
   return true;
  }

//+------------------------------------------------------------------+
//| trade tagging: comment "TGC|<sig>|<tpIdx>|<layer>"               |
//| plus a global variable per ticket as fallback for brokers that   |
//| rewrite comments                                                 |
//+------------------------------------------------------------------+
string MakeComment(const long sig, const int tpIdx, const int layer)
  {
   return TAG + "|" + IntegerToString(sig) + "|" + IntegerToString(tpIdx) + "|" + IntegerToString(layer);
  }

string TicketVar(const ulong ticket)
  {
   return TAG + ".t." + IntegerToString((long)ticket);
  }

void RememberTicket(const ulong ticket, const long sig, const int tpIdx, const int layer)
  {
   if(ticket == 0)
      return;
   GlobalVariableSet(TicketVar(ticket), (double)sig * 1000.0 + tpIdx * 100 + layer);
  }

bool ParseTag(const string comment, const ulong ticket, long &sig, int &tpIdx, int &layer)
  {
   string parts[];
   if(StringSplit(comment, '|', parts) >= 4 && parts[0] == TAG)
     {
      sig   = StringToInteger(parts[1]);
      tpIdx = (int)StringToInteger(parts[2]);
      layer = (int)StringToInteger(parts[3]);
      if(sig > 0)
         return true;
     }
   string gv = TicketVar(ticket);
   if(ticket > 0 && GlobalVariableCheck(gv))
     {
      double v = GlobalVariableGet(gv);
      sig   = (long)MathFloor(v / 1000.0);
      int rest = (int)MathRound(v - sig * 1000.0);
      tpIdx = rest / 100;
      layer = rest % 100;
      return sig > 0;
     }
   return false;
  }

// Select position by index and read its tag. Returns false if not ours.
bool PositionTag(const int index, ulong &ticket, long &sig, int &tpIdx, int &layer)
  {
   ticket = PositionGetTicket(index);
   if(ticket == 0)
      return false;
   if(PositionGetInteger(POSITION_MAGIC) != InpMagic)
      return false;
   ulong ident = (ulong)PositionGetInteger(POSITION_IDENTIFIER);
   return ParseTag(PositionGetString(POSITION_COMMENT), ident, sig, tpIdx, layer);
  }

bool OrderTag(const int index, ulong &ticket, long &sig, int &tpIdx, int &layer)
  {
   ticket = OrderGetTicket(index);
   if(ticket == 0)
      return false;
   if(OrderGetInteger(ORDER_MAGIC) != InpMagic)
      return false;
   return ParseTag(OrderGetString(ORDER_COMMENT), ticket, sig, tpIdx, layer);
  }

string SigVar(const long sig, const string name)
  {
   return TAG + ".s." + IntegerToString(sig) + "." + name;
  }

//+------------------------------------------------------------------+
//| symbol helpers                                                   |
//+------------------------------------------------------------------+
double PipSize(const string symbol)
  {
   if(InpPipSize > 0)
      return InpPipSize;
   string s = Upper(symbol);
   if(StringFind(s, "XAU") >= 0 || StringFind(s, "GOLD") >= 0)
      return 0.1;
   if(StringFind(s, "XAG") >= 0 || StringFind(s, "SILVER") >= 0)
      return 0.01;
   int digits = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
   double point = SymbolInfoDouble(symbol, SYMBOL_POINT);
   if(digits == 3 || digits == 5)
      return point * 10.0;
   return point;
  }

double NormalizePrice(const string symbol, const double price)
  {
   if(price <= 0)
      return 0.0;
   double tick = SymbolInfoDouble(symbol, SYMBOL_TRADE_TICK_SIZE);
   int digits = (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS);
   double p = price;
   if(tick > 0)
      p = MathRound(price / tick) * tick;
   return NormalizeDouble(p, digits);
  }

double NormalizeLots(const string symbol, double lots)
  {
   double step = SymbolInfoDouble(symbol, SYMBOL_VOLUME_STEP);
   double vmin = MathMax(SymbolInfoDouble(symbol, SYMBOL_VOLUME_MIN), InpMinLot);
   double vmax = MathMin(SymbolInfoDouble(symbol, SYMBOL_VOLUME_MAX), InpMaxLot);
   if(step <= 0)
      step = 0.01;
   lots = MathFloor(lots / step + 1e-9) * step;
   if(lots < vmin)
      lots = vmin;
   if(lots > vmax)
      lots = vmax;
   return NormalizeDouble(lots, 8);
  }

bool TrySymbol(const string name)
  {
   if(name == "")
      return false;
   if(!SymbolSelect(name, true))
      return false;
   return SymbolInfoInteger(name, SYMBOL_TRADE_MODE) != SYMBOL_TRADE_MODE_DISABLED;
  }

string MapSymbol(const string base)
  {
   string pairs[];
   int n = StringSplit(InpSymbolMap, ';', pairs);
   for(int i = 0; i < n; i++)
     {
      string kv[];
      if(StringSplit(pairs[i], '=', kv) == 2 && Upper(Trim(kv[0])) == base)
         return Trim(kv[1]);
     }
   return "";
  }

void AddAlias(string &list[], const string name)
  {
   int n = ArraySize(list);
   ArrayResize(list, n + 1);
   list[n] = name;
  }

void BuiltinAliases(const string base, string &list[])
  {
   AddAlias(list, base);
   if(base == "XAUUSD")
     { AddAlias(list, "GOLD"); }
   else if(base == "XAGUSD")
     { AddAlias(list, "SILVER"); }
   else if(base == "US30")
     { AddAlias(list, "DJ30"); AddAlias(list, "WS30"); AddAlias(list, "DJI30"); AddAlias(list, "US30Cash"); }
   else if(base == "NAS100")
     { AddAlias(list, "USTEC"); AddAlias(list, "US100"); AddAlias(list, "NDX100"); AddAlias(list, "NAS100Cash"); }
   else if(base == "US500")
     { AddAlias(list, "SPX500"); AddAlias(list, "SP500"); AddAlias(list, "US500Cash"); }
   else if(base == "GER40")
     { AddAlias(list, "DE40"); AddAlias(list, "DAX40"); AddAlias(list, "GER30"); AddAlias(list, "DE30"); }
   else if(base == "UK100")
     { AddAlias(list, "FTSE100"); }
   else if(base == "USOIL")
     { AddAlias(list, "WTI"); AddAlias(list, "XTIUSD"); AddAlias(list, "USOUSD"); AddAlias(list, "CL"); }
   else if(base == "BTCUSD")
     { AddAlias(list, "BITCOIN"); AddAlias(list, "BTCUSDT"); }
  }

string ResolveSymbol(string base)
  {
   base = Upper(Trim(base));
   string mapped = MapSymbol(base);
   if(mapped != "" && TrySymbol(mapped))
      return mapped;
   string names[];
   BuiltinAliases(base, names);
   for(int i = 0; i < ArraySize(names); i++)
     {
      if(TrySymbol(InpPrefix + names[i] + InpSuffix))
         return InpPrefix + names[i] + InpSuffix;
      if(TrySymbol(names[i]))
         return names[i];
     }
   // auto-detect broker prefix/suffix: shortest tradable symbol containing the name
   string best = "";
   int total = SymbolsTotal(false);
   for(int k = 0; k < ArraySize(names); k++)
     {
      string core = Upper(names[k]);
      for(int i = 0; i < total; i++)
        {
         string s = SymbolName(i, false);
         if(StringFind(Upper(s), core) < 0)
            continue;
         if(StringLen(s) > StringLen(core) + 6)
            continue;
         if(best == "" || StringLen(s) < StringLen(best))
           {
            if(TrySymbol(s))
               best = s;
           }
        }
      if(best != "")
         return best;
     }
   return "";
  }

bool SymbolAllowed(const string base)
  {
   if(Trim(InpAllowedSymbols) == "")
      return true;
   string list[];
   int n = StringSplit(InpAllowedSymbols, ',', list);
   for(int i = 0; i < n; i++)
      if(Upper(Trim(list[i])) == Upper(base))
         return true;
   return false;
  }

//+------------------------------------------------------------------+
//| signal bookkeeping                                               |
//+------------------------------------------------------------------+
bool SignalExists(const long sig)
  {
   if(GlobalVariableCheck(SigVar(sig, "open")))
      return true;
   ulong t; long s; int tp, ly;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
      if(PositionTag(i, t, s, tp, ly) && s == sig)
         return true;
   for(int i = OrdersTotal() - 1; i >= 0; i--)
      if(OrderTag(i, t, s, tp, ly) && s == sig)
         return true;
   return false;
  }

void AddUnique(long &arr[], const long v)
  {
   for(int i = 0; i < ArraySize(arr); i++)
      if(arr[i] == v)
         return;
   int n = ArraySize(arr);
   ArrayResize(arr, n + 1);
   arr[n] = v;
  }

int CountOpenSignals()
  {
   long sigs[];
   ulong t; long s; int tp, ly;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
      if(PositionTag(i, t, s, tp, ly))
         AddUnique(sigs, s);
   for(int i = OrdersTotal() - 1; i >= 0; i--)
      if(OrderTag(i, t, s, tp, ly))
         AddUnique(sigs, s);
   return ArraySize(sigs);
  }

string DupVar(const string symbol, const int dir)
  {
   return TAG + ".d." + symbol + (dir > 0 ? ".B" : ".S");
  }

bool IsDuplicate(const string symbol, const int dir)
  {
   string gv = DupVar(symbol, dir);
   if(!GlobalVariableCheck(gv))
      return false;
   return (double)TimeGMT() - GlobalVariableGet(gv) < InpDuplicateMinutes * 60.0;
  }

//+------------------------------------------------------------------+
//| OPEN                                                             |
//+------------------------------------------------------------------+
void AddEntry(double &prices[], bool &market[], bool &stop[], const double p, const bool isMarket, const bool isStop)
  {
   int n = ArraySize(prices);
   ArrayResize(prices, n + 1);
   ArrayResize(market, n + 1);
   ArrayResize(stop, n + 1);
   prices[n] = p;
   market[n] = isMarket;
   stop[n] = isStop;
  }

// Spread the entry layers over the signal's zone (buy: from zone top down to zone bottom).
void BuildEntries(const int dir, const double price, double lo, double hi, const string orderType,
                  const double pip, const double slPrice, double &prices[], bool &market[], bool &stop[])
  {
   ArrayResize(prices, 0);
   ArrayResize(market, 0);
   ArrayResize(stop, 0);
   int n = (int)MathMax(1, g_layers);
   double step = InpLayerStepPips * pip;
   double dev = InpDeviationPips * pip;
   bool hasEntry = (lo > 0 || hi > 0);
   if(lo <= 0) lo = hi;
   if(hi <= 0) hi = lo;
   if(lo > hi) { double tmp = lo; lo = hi; hi = tmp; }

   if(InpOpenMode == OPEN_MARKET)
     {
      for(int i = 0; i < n; i++)
         AddEntry(prices, market, stop, price, true, false);
      return;
     }

   if(hasEntry && orderType == "STOP")
     {
      double e = (dir > 0) ? hi : lo;
      bool pending = dir * (e - price) > 0;   // stop entry must be beyond the current price
      for(int i = 0; i < n; i++)
         AddEntry(prices, market, stop, pending ? e : price, !pending, pending);
      return;
     }

   double nearP, farP;
   if(!hasEntry)            { nearP = price; farP = price - dir * step * (n - 1); }
   else if(lo == hi)        { nearP = lo;    farP = lo - dir * step * (n - 1); }
   else                     { nearP = (dir > 0) ? hi : lo; farP = (dir > 0) ? lo : hi; }

   if(dir * (price - nearP) > dev)
     {
      // price has not reached the zone yet: all layers as limit orders
      for(int k = 0; k < n; k++)
        {
         double p = (n == 1) ? nearP : nearP + (farP - nearP) * k / (n - 1);
         AddEntry(prices, market, stop, p, false, false);
        }
     }
   else if(dir * (farP - price) > 0)
     {
      // price is already past the far end of the zone: 1 market + limits stepping further
      AddEntry(prices, market, stop, price, true, false);
      for(int k = 1; k < n; k++)
         AddEntry(prices, market, stop, price - dir * step * k, false, false);
     }
   else
     {
      // price is inside the zone: 1 market + limits spread down to the far end
      double start = (dir * (price - nearP) > 0) ? nearP : price;
      AddEntry(prices, market, stop, price, true, false);
      for(int k = 1; k < n; k++)
        {
         double p;
         if(MathAbs(farP - start) < pip)
            p = start - dir * step * k;
         else
            p = start + (farP - start) * k / (n - 1);
         AddEntry(prices, market, stop, p, false, false);
        }
     }

   // never place a layer at or beyond the SL
   if(slPrice > 0)
     {
      double p2[]; bool m2[]; bool s2[];
      for(int i = 0; i < ArraySize(prices); i++)
         if(dir * (prices[i] - slPrice) > pip * 0.5)
            AddEntry(p2, m2, s2, prices[i], market[i], stop[i]);
      ArrayResize(prices, 0); ArrayResize(market, 0); ArrayResize(stop, 0);
      for(int i = 0; i < ArraySize(p2); i++)
         AddEntry(prices, market, stop, p2[i], m2[i], s2[i]);
     }
  }

bool UseTp(const int idx)
  {
   return idx >= 1 && idx <= MAX_TP && g_useTp[idx - 1];
  }

double LotForTp(const int idx)
  {
   if(idx >= 1 && idx <= MAX_TP)
      return g_lots[idx - 1];
   return g_lots[MAX_TP - 1];
  }

void AddTpPlan(int &idx[], double &absTp[], double &relPips[], const int i, const double a, const double r)
  {
   int n = ArraySize(idx);
   ArrayResize(idx, n + 1);
   ArrayResize(absTp, n + 1);
   ArrayResize(relPips, n + 1);
   idx[n] = i;
   absTp[n] = a;
   relPips[n] = r;
  }

// Which TP orders to open for every layer.
void BuildTpPlan(const double &tps[], const bool &present[], const bool &hold[],
                 int &idx[], double &absTp[], double &relPips[])
  {
   ArrayResize(idx, 0); ArrayResize(absTp, 0); ArrayResize(relPips, 0);
   int lastNumeric = 0;
   for(int k = 0; k < MAX_TP; k++)
      if(present[k] && !hold[k])
         lastNumeric = k + 1;

   if(lastNumeric > 0)
     {
      if(g_splitTp)
        {
         for(int k = 0; k < MAX_TP; k++)
           {
            // the app has one "keep a runner" option, whichever TP number says Hold
            bool runner = g_managed && g_holdTp && hold[k];
            if(!present[k] || (!UseTp(k + 1) && !runner))
               continue;
            if(hold[k])
              {
               if(g_holdTp)
                  AddTpPlan(idx, absTp, relPips, k + 1, 0.0, 0.0);
              }
            else
               AddTpPlan(idx, absTp, relPips, k + 1, tps[k], 0.0);
           }
         if(ArraySize(idx) == 0)   // all signal TPs disabled -> use TP1 anyway
           {
            for(int k = 0; k < MAX_TP; k++)
               if(present[k] && !hold[k])
                 { AddTpPlan(idx, absTp, relPips, k + 1, tps[k], 0.0); break; }
           }
        }
      else
        {
         int pick = InpSingleTp;
         if(pick < 1 || pick > MAX_TP || !present[pick - 1] || hold[pick - 1])
            pick = lastNumeric;
         AddTpPlan(idx, absTp, relPips, pick, tps[pick - 1], 0.0);
        }
      return;
     }

   // signal has no TP prices
   if(InpNoTpMode == NOTP_FIXED)
     {
      if(InpFixedTp1Pips > 0) AddTpPlan(idx, absTp, relPips, 1, 0.0, InpFixedTp1Pips);
      if(InpFixedTp2Pips > 0) AddTpPlan(idx, absTp, relPips, 2, 0.0, InpFixedTp2Pips);
      if(InpFixedTp3Pips > 0) AddTpPlan(idx, absTp, relPips, 3, 0.0, InpFixedTp3Pips);
     }
   if(ArraySize(idx) == 0)
      AddTpPlan(idx, absTp, relPips, 0, 0.0, 0.0);
  }

bool PlaceOrder(const string symbol, const int dir, const PlannedOrder &o, const long sig)
  {
   string comment = MakeComment(sig, o.tpIdx, o.layer);
   double sl = NormalizePrice(symbol, o.sl);
   double tp = NormalizePrice(symbol, o.tp);
   double price = NormalizePrice(symbol, o.entry);
   g_trade.SetTypeFillingBySymbol(symbol);
   bool ok;
   if(o.market)
      ok = (dir > 0) ? g_trade.Buy(o.lots, symbol, 0.0, sl, tp, comment)
                     : g_trade.Sell(o.lots, symbol, 0.0, sl, tp, comment);
   else if(o.stop)
      ok = (dir > 0) ? g_trade.BuyStop(o.lots, price, symbol, sl, tp, ORDER_TIME_GTC, 0, comment)
                     : g_trade.SellStop(o.lots, price, symbol, sl, tp, ORDER_TIME_GTC, 0, comment);
   else
      ok = (dir > 0) ? g_trade.BuyLimit(o.lots, price, symbol, sl, tp, ORDER_TIME_GTC, 0, comment)
                     : g_trade.SellLimit(o.lots, price, symbol, sl, tp, ORDER_TIME_GTC, 0, comment);
   uint rc = g_trade.ResultRetcode();
   string what = (o.market ? "market" : (o.stop ? "stop" : "limit")) + " L" + IntegerToString(o.layer) +
                 " TP" + IntegerToString(o.tpIdx) + " " + DoubleToString(o.lots, 2) + " lots";
   if(!ok || (rc != TRADE_RETCODE_DONE && rc != TRADE_RETCODE_PLACED && rc != TRADE_RETCODE_DONE_PARTIAL))
     {
      Log("  FAILED " + what + (o.market ? "" : " @ " + DoubleToString(price, (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS))) +
          ": " + IntegerToString(rc) + " " + g_trade.ResultRetcodeDescription());
      return false;
     }
   RememberTicket(g_trade.ResultOrder(), sig, o.tpIdx, o.layer);
   return true;
  }

bool HandleOpen(const long sig, const bool fromApp)
  {
   if(!LoadTradeSettings(fromApp))
     { Log("Signal #" + IntegerToString(sig) + " rejected: invalid lot/layer/TP settings received from the app"); return false; }
   long ts = ArgL("ts", 0);
   if(InpMaxSignalAgeSec > 0 && ts > 0 && (long)TimeGMT() - ts > InpMaxSignalAgeSec)
     {
      Log("Signal #" + IntegerToString(sig) + " rejected: too old (" + IntegerToString((long)TimeGMT() - ts) + "s)");
      return false;
     }
   if(SignalExists(sig))
     {
      Log("Signal #" + IntegerToString(sig) + " already opened");
      return false;
     }
   string side = Arg("side");
   int dir = (side == "BUY") ? 1 : ((side == "SELL") ? -1 : 0);
   if(dir == 0)
     { Log("Invalid side '" + side + "'"); return false; }
   if((InpDirection == DIRF_BUY && dir < 0) || (InpDirection == DIRF_SELL && dir > 0))
     { Log("Signal #" + IntegerToString(sig) + " skipped: " + side + " disabled"); return false; }

   string base = Arg("symbol");
   if(!SymbolAllowed(base))
     { Log("Signal #" + IntegerToString(sig) + " skipped: " + base + " not in allowed symbols"); return false; }
   string symbol = ResolveSymbol(base);
   if(symbol == "")
     { Log("Symbol " + base + " not found at this broker (set Symbol map / prefix / suffix)"); return false; }
   if(InpMaxOpenSignals >= 0 && CountOpenSignals() >= InpMaxOpenSignals)
     { Log("Signal #" + IntegerToString(sig) + " skipped: max open signals reached"); return false; }
   if(InpCheckDuplicates && IsDuplicate(symbol, dir))
     { Log("Signal #" + IntegerToString(sig) + " skipped: duplicate " + side + " " + symbol); return false; }

   double pip = PipSize(symbol);
   MqlTick tick;
   if(!SymbolInfoTick(symbol, tick) || tick.ask <= 0)
     { Log("No price for " + symbol); return false; }
   double price = (dir > 0) ? tick.ask : tick.bid;

   double entryLo = ArgD("entry_lo", 0.0);
   double entryHi = ArgD("entry_hi", 0.0);
   double signalSl = ArgD("sl", 0.0);
   double tps[MAX_TP];
   bool present[MAX_TP];
   bool hold[MAX_TP];
   for(int k = 0; k < MAX_TP; k++)
     {
      string v = Arg("tp" + IntegerToString(k + 1), "");
      present[k] = (v != "");
      hold[k] = (v == "HOLD");
      tps[k] = (present[k] && !hold[k]) ? StringToDouble(v) : 0.0;
     }

   // SL decision
   bool slFixed = false;
   double slPrice = 0.0;
   if(InpSlMode == SLM_SIGNAL)
     {
      if(signalSl > 0)
         slPrice = signalSl;
      else if(InpNoSlMode == NOSL_SKIP)
        { Log("Signal #" + IntegerToString(sig) + " skipped: no SL"); return false; }
      else if(InpNoSlMode == NOSL_FIXED)
         slFixed = true;
     }
   else if(InpSlMode == SLM_FIXED)
      slFixed = true;
   if(slFixed && InpFixedSlPips <= 0)
      slFixed = false;
   if(slPrice > 0 && dir * (price - slPrice) <= 0)
     { Log("Signal #" + IntegerToString(sig) + " skipped: price " + DoubleToString(price, _Digits) + " is already beyond SL"); return false; }

   double prices[]; bool isMarket[]; bool isStop[];
   BuildEntries(dir, price, entryLo, entryHi, Arg("order_type"), pip, slPrice, prices, isMarket, isStop);
   int tpIdx[]; double tpAbs[]; double tpRel[];
   BuildTpPlan(tps, present, hold, tpIdx, tpAbs, tpRel);

   // plan all orders
   PlannedOrder orders[];
   int count = 0;
   for(int L = 0; L < ArraySize(prices); L++)
     {
      double e = isMarket[L] ? price : prices[L];
      for(int j = 0; j < ArraySize(tpIdx); j++)
        {
         PlannedOrder o;
         o.entry = e;
         o.market = isMarket[L];
         o.stop = isStop[L];
         o.layer = L + 1;
         o.tpIdx = tpIdx[j];
         o.tp = (tpAbs[j] > 0) ? tpAbs[j] : ((tpRel[j] > 0) ? e + dir * tpRel[j] * pip : 0.0);
         o.sl = slFixed ? e - dir * InpFixedSlPips * pip : slPrice;
         o.lots = LotForTp(o.tpIdx);
         if(o.tp > 0 && dir * (o.tp - e) <= 0)
            continue;   // TP already passed for this layer
         ArrayResize(orders, count + 1);
         orders[count++] = o;
        }
     }
   if(count == 0)
     { Log("Signal #" + IntegerToString(sig) + ": nothing to open (TPs already passed?)"); return false; }

   // risk based lots: same lot for every order so the total loss at SL = risk %
   if(g_riskLots)
     {
      double money = (InpMoneyRef == MREF_EQUITY) ? AccountInfoDouble(ACCOUNT_EQUITY) : AccountInfoDouble(ACCOUNT_BALANCE);
      double riskMoney = money * g_riskPercent / 100.0;
      double lossPerLot = 0.0;
      bool allHaveSl = true;
      for(int i = 0; i < count; i++)
        {
         if(orders[i].sl <= 0) { allHaveSl = false; break; }
         double profit = 0.0;
         ENUM_ORDER_TYPE ot = (dir > 0) ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
         if(OrderCalcProfit(ot, symbol, 1.0, orders[i].entry, orders[i].sl, profit))
            lossPerLot += MathAbs(profit);
        }
      if(allHaveSl && lossPerLot > 0)
        {
         double lot = riskMoney / lossPerLot;
         for(int i = 0; i < count; i++)
            orders[i].lots = lot;
        }
      else
         Log("Risk lots need an SL on every order - using fixed lots");
     }
   for(int i = 0; i < count; i++)
      orders[i].lots = NormalizeLots(symbol, orders[i].lots);

   Log("Signal #" + IntegerToString(sig) + " " + side + " " + symbol + " (" + IntegerToString(ArraySize(prices)) +
       " layers x " + IntegerToString(ArraySize(tpIdx)) + " TP) price " + DoubleToString(price, (int)SymbolInfoInteger(symbol, SYMBOL_DIGITS)));
   int placed = 0;
   for(int i = 0; i < count; i++)
      if(PlaceOrder(symbol, dir, orders[i], sig))
         placed++;

   if(placed > 0)
     {
      GlobalVariableSet(SigVar(sig, "open"), (double)TimeGMT());
      GlobalVariableSet(DupVar(symbol, dir), (double)TimeGMT());
      for(int k = 0; k < MAX_TP; k++)
         if(tps[k] > 0)
            GlobalVariableSet(SigVar(sig, "tp" + IntegerToString(k + 1)), tps[k]);
     }
   Log("Placed " + IntegerToString(placed) + "/" + IntegerToString(count) + " orders");
   return placed > 0;
  }

//+------------------------------------------------------------------+
//| UPDATE actions                                                   |
//+------------------------------------------------------------------+
int DeletePendings(const long sig)
  {
   int n = 0;
   ulong t; long s; int tp, ly;
   for(int i = OrdersTotal() - 1; i >= 0; i--)
      if(OrderTag(i, t, s, tp, ly) && s == sig)
         if(g_trade.OrderDelete(t))
            n++;
   return n;
  }

int CloseSignal(const long sig)
  {
   int n = 0;
   ulong t; long s; int tp, ly;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
      if(PositionTag(i, t, s, tp, ly) && s == sig)
         if(g_trade.PositionClose(t))
            n++;
   return n;
  }

// Close pct% of the signal's volume, starting with the nearest-TP orders.
void PartialClose(const long sig, const double pct)
  {
   ulong tickets[]; int ranks[]; double vols[]; double profits[];
   ulong t; long s; int tp, ly;
   double total = 0.0;
   string symbol = "";
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      if(!PositionTag(i, t, s, tp, ly) || s != sig)
         continue;
      int n = ArraySize(tickets);
      ArrayResize(tickets, n + 1); ArrayResize(ranks, n + 1); ArrayResize(vols, n + 1); ArrayResize(profits, n + 1);
      tickets[n] = t;
      ranks[n] = (tp == 0) ? 99 : tp;
      vols[n] = PositionGetDouble(POSITION_VOLUME);
      profits[n] = PositionGetDouble(POSITION_PROFIT);
      total += vols[n];
      symbol = PositionGetString(POSITION_SYMBOL);
     }
   int count = ArraySize(tickets);
   if(count == 0)
     { Log("Partial close: no open positions for #" + IntegerToString(sig)); return; }
   // sort: lowest TP index first, then most profitable first
   for(int i = 1; i < count; i++)
      for(int j = i; j > 0; j--)
        {
         bool swap = ranks[j] < ranks[j - 1] || (ranks[j] == ranks[j - 1] && profits[j] > profits[j - 1]);
         if(!swap) break;
         ulong tt = tickets[j]; tickets[j] = tickets[j - 1]; tickets[j - 1] = tt;
         int rr = ranks[j]; ranks[j] = ranks[j - 1]; ranks[j - 1] = rr;
         double vv = vols[j]; vols[j] = vols[j - 1]; vols[j - 1] = vv;
         double pp = profits[j]; profits[j] = profits[j - 1]; profits[j - 1] = pp;
        }
   double step = SymbolInfoDouble(symbol, SYMBOL_VOLUME_STEP);
   double vmin = SymbolInfoDouble(symbol, SYMBOL_VOLUME_MIN);
   if(step <= 0) step = 0.01;
   double target = MathMax(step, MathRound(total * pct / 100.0 / step) * step);
   double remaining = target;
   double closed = 0.0;
   for(int i = 0; i < count && remaining > step * 0.5; i++)
     {
      if(vols[i] <= remaining + step * 0.5)
        {
         if(g_trade.PositionClose(tickets[i]))
           { remaining -= vols[i]; closed += vols[i]; }
        }
      else
        {
         double part = MathFloor(remaining / step + 1e-9) * step;
         if(part >= vmin && vols[i] - part >= vmin)
            if(g_trade.PositionClosePartial(tickets[i], part))
              { remaining -= part; closed += part; }
         break;
        }
     }
   Log("Partial close " + DoubleToString(pct, 1) + "% of #" + IntegerToString(sig) + ": closed " +
       DoubleToString(closed, 2) + " of " + DoubleToString(total, 2) + " lots");
  }

// Move SL of every open position of the signal to 'level' (if it is an improvement and valid).
int MoveSignalSl(const long sig, const bool toBreakeven, const double level)
  {
   int moved = 0, skipped = 0;
   ulong t; long s; int tp, ly;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      if(!PositionTag(i, t, s, tp, ly) || s != sig)
         continue;
      string symbol = PositionGetString(POSITION_SYMBOL);
      int dir = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY) ? 1 : -1;
      double open = PositionGetDouble(POSITION_PRICE_OPEN);
      double curSl = PositionGetDouble(POSITION_SL);
      double curTp = PositionGetDouble(POSITION_TP);
      double pip = PipSize(symbol);
      double newSl = toBreakeven ? open + dir * InpBreakevenPips * pip : level;
      newSl = NormalizePrice(symbol, newSl);
      MqlTick tick;
      SymbolInfoTick(symbol, tick);
      double market = (dir > 0) ? tick.bid : tick.ask;
      double minDist = SymbolInfoInteger(symbol, SYMBOL_TRADE_STOPS_LEVEL) * SymbolInfoDouble(symbol, SYMBOL_POINT);
      if(curSl > 0 && dir * (newSl - curSl) <= 0)
         continue;                        // already at or better than that level
      if(dir * (market - newSl) <= minDist)
        { skipped++; continue; }          // price is not far enough past that level
      if(g_trade.PositionModify(t, newSl, curTp))
         moved++;
      else
         Log("  SL modify failed for " + IntegerToString((long)t) + ": " + g_trade.ResultRetcodeDescription());
     }
   if(skipped > 0)
      Log("  " + IntegerToString(skipped) + " position(s) kept their SL: price has not moved far enough");
   return moved;
  }

void ModifySignal(const long sig)
  {
   double newSl = ArgD("new_sl", 0.0);
   double newTp[MAX_TP];
   bool anyTp = false;
   for(int k = 0; k < MAX_TP; k++)
     {
      newTp[k] = ArgD("new_tp" + IntegerToString(k + 1), 0.0);
      if(newTp[k] > 0)
        {
         anyTp = true;
         GlobalVariableSet(SigVar(sig, "tp" + IntegerToString(k + 1)), newTp[k]);
        }
     }
   if(newSl <= 0 && !anyTp)
      return;
   int n = 0;
   ulong t; long s; int tp, ly;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      if(!PositionTag(i, t, s, tp, ly) || s != sig)
         continue;
      string symbol = PositionGetString(POSITION_SYMBOL);
      double sl = (newSl > 0) ? NormalizePrice(symbol, newSl) : PositionGetDouble(POSITION_SL);
      double tpv = (tp >= 1 && tp <= MAX_TP && newTp[tp - 1] > 0) ? NormalizePrice(symbol, newTp[tp - 1]) : PositionGetDouble(POSITION_TP);
      if(g_trade.PositionModify(t, sl, tpv))
         n++;
      else
         Log("  modify failed for position " + IntegerToString((long)t) + ": " + g_trade.ResultRetcodeDescription());
     }
   for(int i = OrdersTotal() - 1; i >= 0; i--)
     {
      if(!OrderTag(i, t, s, tp, ly) || s != sig)
         continue;
      string symbol = OrderGetString(ORDER_SYMBOL);
      double sl = (newSl > 0) ? NormalizePrice(symbol, newSl) : OrderGetDouble(ORDER_SL);
      double tpv = (tp >= 1 && tp <= MAX_TP && newTp[tp - 1] > 0) ? NormalizePrice(symbol, newTp[tp - 1]) : OrderGetDouble(ORDER_TP);
      if(g_trade.OrderModify(t, OrderGetDouble(ORDER_PRICE_OPEN), sl, tpv, ORDER_TIME_GTC, 0))
         n++;
      else
         Log("  modify failed for order " + IntegerToString((long)t) + ": " + g_trade.ResultRetcodeDescription());
     }
   Log("Modified " + IntegerToString(n) + " position(s)/order(s) of #" + IntegerToString(sig));
  }

void AddLayer(const long sig)
  {
   ulong t; long s; int tp, ly;
   ulong refTicket = 0;
   int refTp = 99, maxLayer = 0;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      if(!PositionTag(i, t, s, tp, ly) || s != sig)
         continue;
      if(ly > maxLayer) maxLayer = ly;
      int rank = (tp == 0) ? 98 : tp;
      if(rank < refTp) { refTp = rank; refTicket = t; }
     }
   if(refTicket == 0 || !PositionSelectByTicket(refTicket))
     { Log("Layer: no open position for #" + IntegerToString(sig)); return; }
   PlannedOrder o;
   string symbol = PositionGetString(POSITION_SYMBOL);
   int dir = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY) ? 1 : -1;
   o.entry = 0; o.market = true; o.stop = false;
   o.sl = PositionGetDouble(POSITION_SL);
   o.tp = PositionGetDouble(POSITION_TP);
   o.tpIdx = (refTp >= 98) ? 0 : refTp;
   o.layer = maxLayer + 1;
   o.lots = NormalizeLots(symbol, PositionGetDouble(POSITION_VOLUME) * InpLayerLotMult);
   if(PlaceOrder(symbol, dir, o, sig))
      Log("Layer added to #" + IntegerToString(sig));
  }

bool HandleUpdate(const long sig)
  {
   string id = "#" + IntegerToString(sig);
   bool did = false;
   if(ArgFlag("sl_hit") || ArgFlag("close_all"))
     {
      if(!InpFollowClose)
        { Log("Close for " + id + " ignored (disabled in inputs)"); return false; }
      int d = DeletePendings(sig);
      int c = CloseSignal(sig);
      Log((ArgFlag("sl_hit") ? "SL hit message: " : "Close: ") + id + " closed " + IntegerToString(c) +
          " position(s), deleted " + IntegerToString(d) + " pending");
      return true;
     }
   if(ArgFlag("cancel_pending"))
     {
      Log("Cancel: deleted " + IntegerToString(DeletePendings(sig)) + " pending order(s) of " + id);
      did = true;
     }
   double pct = ArgD("close_pct", 0.0);
   bool be = ArgFlag("breakeven");
   if(InpDeletePendingOnUpdate && ((pct > 0 && InpFollowPartial) || (be && InpFollowBreakeven)))
     {
      int d = DeletePendings(sig);
      if(d > 0)
         Log("Deleted " + IntegerToString(d) + " unfilled layer(s) of " + id);
     }
   if(pct > 0)
     {
      if(InpFollowPartial)
        {
         PartialClose(sig, (InpPartialOverride > 0) ? InpPartialOverride : pct);
         did = true;
        }
      else
         Log("Partial close ignored (disabled in inputs)");
     }
   if(be)
     {
      if(InpFollowBreakeven)
        {
         Log("Breakeven: moved SL on " + IntegerToString(MoveSignalSl(sig, true, 0.0)) + " position(s) of " + id);
         did = true;
        }
      else
         Log("Breakeven ignored (disabled in inputs)");
     }
   if(Arg("new_sl") != "" || Arg("new_tp1") != "" || Arg("new_tp2") != "" || Arg("new_tp3") != "" ||
      Arg("new_tp4") != "" || Arg("new_tp5") != "")
     {
      if(InpFollowModify)
        { ModifySignal(sig); did = true; }
      else
         Log("Modify ignored (disabled in inputs)");
     }
   if(ArgFlag("layer"))
     {
      if(InpFollowLayer)
        { AddLayer(sig); did = true; }
      else
         Log("Layer message ignored (disabled in inputs)");
     }
   if(!did)
      Log("Update for " + id + ": nothing to do");
   return did;
  }

//+------------------------------------------------------------------+
//| TP hit detection inside MT5                                      |
//+------------------------------------------------------------------+
void OnTradeTransaction(const MqlTradeTransaction &trans, const MqlTradeRequest &request, const MqlTradeResult &result)
  {
   if(g_lock == INVALID_HANDLE)
      return;   // standby copy
   if(trans.type != TRADE_TRANSACTION_DEAL_ADD)
      return;
   if(!HistoryDealSelect(trans.deal))
      return;
   if(HistoryDealGetInteger(trans.deal, DEAL_ENTRY) != DEAL_ENTRY_OUT)
      return;
   if(HistoryDealGetInteger(trans.deal, DEAL_REASON) != DEAL_REASON_TP)
      return;
   ulong posId = (ulong)HistoryDealGetInteger(trans.deal, DEAL_POSITION_ID);
   long sig; int tp, ly;
   if(!ParseTag("", posId, sig, tp, ly))
      return;
   double hitPrice = HistoryDealGetDouble(trans.deal, DEAL_PRICE);
   GlobalVariableSet(SigVar(sig, "hit" + IntegerToString(tp)), hitPrice);
   g_trade.SetExpertMagicNumber((ulong)InpMagic);

   if(InpDeletePendingOnTp)
     {
      int d = DeletePendings(sig);
      if(d > 0) Print("TP", tp, " hit on #", sig, ": deleted ", d, " unfilled layer(s)");
     }
   ENUM_TPHIT_ACTION action = TPHIT_NONE;
   if(tp == 1) action = InpOnTp1Hit;
   else if(tp == 2) action = InpOnTp2Hit;
   else if(tp == 3) action = InpOnTp3Hit;
   if(action == TPHIT_BE || (action == TPHIT_PREV_TP && tp == 1))
      Print("TP", tp, " hit on #", sig, ": breakeven on ", MoveSignalSl(sig, true, 0.0), " position(s)");
   else if(action == TPHIT_PREV_TP)
     {
      string gv = SigVar(sig, "tp" + IntegerToString(tp - 1));
      if(GlobalVariableCheck(gv))
         Print("TP", tp, " hit on #", sig, ": SL to TP", tp - 1, " on ", MoveSignalSl(sig, false, GlobalVariableGet(gv)), " position(s)");
     }
  }

//+------------------------------------------------------------------+
//| periodic management                                              |
//+------------------------------------------------------------------+
void ManagePendingExpiry()
  {
   if(InpPendingExpiryHrs <= 0)
      return;
   ulong t; long s; int tp, ly;
   for(int i = OrdersTotal() - 1; i >= 0; i--)
     {
      if(!OrderTag(i, t, s, tp, ly))
         continue;
      datetime setup = (datetime)OrderGetInteger(ORDER_TIME_SETUP);
      if(TimeCurrent() - setup > InpPendingExpiryHrs * 3600)
         if(g_trade.OrderDelete(t))
            Print("Expired pending layer ", t, " of #", s);
     }
  }

void ManageTrailing()
  {
   ulong t; long s; int tp, ly;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      if(!PositionTag(i, t, s, tp, ly))
         continue;
      string symbol = PositionGetString(POSITION_SYMBOL);
      int dir = (PositionGetInteger(POSITION_TYPE) == POSITION_TYPE_BUY) ? 1 : -1;
      double pip = PipSize(symbol);
      double open = PositionGetDouble(POSITION_PRICE_OPEN);
      double curSl = PositionGetDouble(POSITION_SL);
      MqlTick tick;
      if(!SymbolInfoTick(symbol, tick))
         continue;
      double market = (dir > 0) ? tick.bid : tick.ask;
      if(dir * (market - open) < InpTrailStartPips * pip)
         continue;
      double newSl = NormalizePrice(symbol, market - dir * InpTrailDistPips * pip);
      if(curSl > 0 && dir * (newSl - curSl) < InpTrailStepPips * pip)
         continue;
      g_trade.PositionModify(t, newSl, PositionGetDouble(POSITION_TP));
     }
  }

void ManageAutoClose()
  {
   ulong t; long s; int tp, ly;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
     {
      if(!PositionTag(i, t, s, tp, ly))
         continue;
      datetime opened = (datetime)PositionGetInteger(POSITION_TIME);
      if(TimeCurrent() - opened > InpAutoCloseLosingHrs * 3600 && PositionGetDouble(POSITION_PROFIT) < 0)
         if(g_trade.PositionClose(t))
            Print("Auto-closed losing position ", t, " of #", s);
     }
  }

void WriteHeartbeat()
  {
   int positions = 0, orders = 0;
   ulong t; long s; int tp, ly;
   for(int i = PositionsTotal() - 1; i >= 0; i--)
      if(PositionTag(i, t, s, tp, ly)) positions++;
   for(int i = OrdersTotal() - 1; i >= 0; i--)
      if(OrderTag(i, t, s, tp, ly)) orders++;
   bool tradeAllowed = TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) && MQLInfoInteger(MQL_TRADE_ALLOWED);
   string tmp = BRIDGE_DIR + "\\status.tmp";
   int h = FileOpen(tmp, FILE_WRITE | FILE_TXT | FILE_ANSI);
   if(h == INVALID_HANDLE)
      return;
   FileWriteString(h, "version=" + EA_VERSION + "\r\n");
   FileWriteString(h, "time=" + IntegerToString((long)TimeGMT()) + "\r\n");
   FileWriteString(h, "login=" + IntegerToString(AccountInfoInteger(ACCOUNT_LOGIN)) + "\r\n");
   FileWriteString(h, "server=" + AccountInfoString(ACCOUNT_SERVER) + "\r\n");
   FileWriteString(h, "currency=" + AccountInfoString(ACCOUNT_CURRENCY) + "\r\n");
   FileWriteString(h, "balance=" + DoubleToString(AccountInfoDouble(ACCOUNT_BALANCE), 2) + "\r\n");
   FileWriteString(h, "equity=" + DoubleToString(AccountInfoDouble(ACCOUNT_EQUITY), 2) + "\r\n");
   FileWriteString(h, "trade_allowed=" + (tradeAllowed ? "1" : "0") + "\r\n");
   FileWriteString(h, "hedging=" + (AccountInfoInteger(ACCOUNT_MARGIN_MODE) == ACCOUNT_MARGIN_MODE_RETAIL_HEDGING ? "1" : "0") + "\r\n");
   FileWriteString(h, "positions=" + IntegerToString(positions) + "\r\n");
   FileWriteString(h, "orders=" + IntegerToString(orders) + "\r\n");
   FileWriteString(h, "signals=" + IntegerToString(CountOpenSignals()) + "\r\n");
   FileWriteString(h, "waiting=" + IntegerToString(g_waiting) + "\r\n");
   FileWriteString(h, "processed=" + IntegerToString(g_processed) + "\r\n");
   FileWriteString(h, "last=" + g_lastResult + "\r\n");
   FileWriteString(h, "symbol=" + _Symbol + "\r\n");
   FileWriteString(h, "data_path=" + TerminalInfoString(TERMINAL_DATA_PATH) + "\r\n");
   FileClose(h);
   FileMove(tmp, 0, STATUS_FILE, FILE_REWRITE);
   g_lastBeat = TimeLocal();
  }

void WriteAck(const string name, const bool ok)
  {
   string base = StringSubstr(name, 0, StringLen(name) - 4);
   string tmp = OUTBOX_DIR + "\\" + base + ".tmp";
   int h = FileOpen(tmp, FILE_WRITE | FILE_TXT | FILE_ANSI);
   if(h == INVALID_HANDLE)
      return;
   FileWriteString(h, "cmd=" + base + "\r\n");
   FileWriteString(h, "ok=" + (ok ? "1" : "0") + "\r\n");
   FileWriteString(h, "sig=" + Arg("sig") + "\r\n");
   for(int i = 0; i < ArraySize(g_log); i++)
     {
      string line = g_log[i];
      StringReplace(line, "\r", " ");
      StringReplace(line, "\n", " ");
      FileWriteString(h, "log=" + line + "\r\n");
     }
   FileClose(h);
   FileMove(tmp, 0, OUTBOX_DIR + "\\" + base + ".ack", FILE_REWRITE);
  }

void ProcessInbox()
  {
   string names[];
   string fname;
   long h = FileFindFirst(INBOX_DIR + "\\*.cmd", fname);
   if(h == INVALID_HANDLE)
     {
      g_waiting = 0;
      return;
     }
   int n = 0;
   do
     {
      ArrayResize(names, n + 1);
      names[n++] = fname;
     }
   while(FileFindNext(h, fname));
   FileFindClose(h);
   g_waiting = n;
   if(n == 0)
      return;

   if(!TerminalInfoInteger(TERMINAL_TRADE_ALLOWED) || !MQLInfoInteger(MQL_TRADE_ALLOWED))
     {
      if(!g_warnedTrade)
         Print("TG2MT5: ", n, " command(s) waiting - enable Algo Trading (toolbar) and 'Allow Algo Trading' in the EA properties");
      g_warnedTrade = true;
      return;   // keep files; OPEN commands expire via InpMaxSignalAgeSec
     }
   g_warnedTrade = false;
   SortStrings(names);
   for(int i = 0; i < n; i++)
     {
      string path = INBOX_DIR + "\\" + names[i];
      if(AlreadyDone(names[i]))
        {
         FileDelete(path);   // executed before but could not be deleted then
         continue;
        }
      MarkDone(names[i]);
      ArrayResize(g_log, 0);
      Print("TG2MT5: received command ", names[i]);
      bool ok = false;
      if(LoadCommand(path))
        {
         long sig = ArgL("sig", 0);
         string action = Arg("action");
         if(sig <= 0)
            Log("Command without signal id");
         else if(action == "OPEN")
            ok = HandleOpen(sig, false);
         else if(action == "OPEN_APP")   // OPEN + trade settings chosen in the app
            ok = HandleOpen(sig, true);
         else if(action == "UPDATE")
            ok = HandleUpdate(sig);
         else
            Log("Unknown action '" + action + "'");
        }
      else
         Log("Could not read " + path);
      WriteAck(names[i], ok);
      g_processed++;
      g_lastResult = (ok ? "OK: " : "FAILED: ") + (ArraySize(g_log) > 0 ? g_log[ArraySize(g_log) - 1] : "");
      StringReplace(g_lastResult, "\r", " ");
      StringReplace(g_lastResult, "\n", " ");
      if(!FileDelete(path))
         Print("TG2MT5: could not delete ", path, " error ", GetLastError());
     }
   g_waiting = 0;
   WriteHeartbeat();
  }

//+------------------------------------------------------------------+
//| EA events                                                        |
//+------------------------------------------------------------------+
// Only one copy of the EA may be active per terminal, or a signal could be traded twice.
// The file is opened without sharing, so a second copy cannot open it.
bool AcquireLock()
  {
   if(g_lock != INVALID_HANDLE)
      return true;
   g_lastLockTry = TimeLocal();
   g_lock = FileOpen(LOCK_FILE, FILE_WRITE | FILE_BIN);
   return g_lock != INVALID_HANDLE;
  }

int OnInit()
  {
   g_trade.SetExpertMagicNumber((ulong)InpMagic);
   g_trade.SetDeviationInPoints((ulong)InpSlippagePoints);
   g_trade.SetAsyncMode(false);
   FolderCreate(BRIDGE_DIR);
   FolderCreate(INBOX_DIR);
   FolderCreate(OUTBOX_DIR);
   if(AccountInfoInteger(ACCOUNT_MARGIN_MODE) != ACCOUNT_MARGIN_MODE_RETAIL_HEDGING)
      Print("TG2MT5 WARNING: this is not a hedging account - layers and per-TP orders will merge into one position.");
   EventSetMillisecondTimer((int)MathMax(100, InpTimerMs));
   if(!AcquireLock())
     {
      Print("TG2MT5: another copy of this EA is already active in this terminal. This one stays on standby.");
      return INIT_SUCCEEDED;
     }
   WriteHeartbeat();
   Print("TG2MT5 Copier EA ", EA_VERSION, " started on account ", AccountInfoInteger(ACCOUNT_LOGIN),
         ". Reading commands from ", TerminalInfoString(TERMINAL_DATA_PATH), "\\MQL5\\Files\\", INBOX_DIR);
   return INIT_SUCCEEDED;
  }

void OnDeinit(const int reason)
  {
   EventKillTimer();
   if(g_lock != INVALID_HANDLE)
     {
      FileClose(g_lock);
      g_lock = INVALID_HANDLE;
     }
  }

void OnTick()
  {
  }

void OnTimer()
  {
   if(g_lock == INVALID_HANDLE)
     {
      if(TimeLocal() - g_lastLockTry < 2 || !AcquireLock())
         return;   // standby: another copy is active
      Print("TG2MT5: this copy of the EA is now the active one.");
     }
   ProcessInbox();
   ManagePendingExpiry();
   if(InpUseTrailing)
      ManageTrailing();
   if(InpAutoCloseLosingHrs > 0)
      ManageAutoClose();
   if(TimeLocal() - g_lastBeat >= 3)
      WriteHeartbeat();
  }
//+------------------------------------------------------------------+

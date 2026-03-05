'''
Adaptive Monte Carlo Poker Bot — IIT Pokerbots 2026
Sneak Peek Hold'em

Layers:
  1. Preflop hand strength table (169 canonical hands, instant lookup)
  2. Monte Carlo equity engine (eval7, revealed card constraints)
  3. Smart auction bidding (info value + opponent bid modeling)
  4. Opponent modeling (3-phase: explore → calibrate → exploit)
  5. Time budget management (dynamic MC iteration scaling)
'''

from pkbot.actions import ActionFold, ActionCall, ActionCheck, ActionRaise, ActionBid
from pkbot.states import GameInfo, PokerState
from pkbot.base import BaseBot
from pkbot.runner import parse_args, run_bot

import eval7
import random
import math

# ============================================================
#  CONSTANTS
# ============================================================
RANK_ORDER = '23456789TJQKA'
RANK_VAL = {r: i for i, r in enumerate(RANK_ORDER)}

# Pre-build eval7 card lookup (avoids repeated Card construction)
_DECK = eval7.Deck()
CARD_MAP = {str(c): c for c in _DECK.cards}
ALL_CARD_STRS = list(CARD_MAP.keys())

def _c(s):
    '''Fast string → eval7.Card lookup.'''
    return CARD_MAP[s]

# ============================================================
#  PREFLOP EQUITY TABLE  (vs random hand, heads-up)
#  Suited (s), Offsuit (o), Pairs (no suffix)
# ============================================================
PREFLOP_EQUITY = {
    # -- Pairs --
    'AA': .852, 'KK': .824, 'QQ': .800, 'JJ': .775, 'TT': .750,
    '99': .720, '88': .691, '77': .662, '66': .634, '55': .605,
    '44': .577, '33': .550, '22': .524,
    # -- Suited Ax --
    'AKs': .670, 'AQs': .662, 'AJs': .654, 'ATs': .647, 'A9s': .627,
    'A8s': .622, 'A7s': .617, 'A6s': .609, 'A5s': .612, 'A4s': .604,
    'A3s': .598, 'A2s': .593,
    # -- Suited Kx --
    'KQs': .634, 'KJs': .626, 'KTs': .620, 'K9s': .604, 'K8s': .589,
    'K7s': .582, 'K6s': .574, 'K5s': .566, 'K4s': .558, 'K3s': .553,
    'K2s': .547,
    # -- Suited Qx --
    'QJs': .606, 'QTs': .601, 'Q9s': .583, 'Q8s': .568, 'Q7s': .559,
    'Q6s': .553, 'Q5s': .544, 'Q4s': .536, 'Q3s': .530, 'Q2s': .524,
    # -- Suited Jx --
    'JTs': .586, 'J9s': .572, 'J8s': .556, 'J7s': .545, 'J6s': .534,
    'J5s': .526, 'J4s': .518, 'J3s': .512, 'J2s': .507,
    # -- Suited Tx --
    'T9s': .568, 'T8s': .554, 'T7s': .540, 'T6s': .527, 'T5s': .515,
    'T4s': .508, 'T3s': .501, 'T2s': .496,
    # -- Suited 9x --
    '98s': .548, '97s': .536, '96s': .521, '95s': .507, '94s': .496,
    '93s': .490, '92s': .484,
    # -- Suited 8x --
    '87s': .535, '86s': .521, '85s': .505, '84s': .491, '83s': .480,
    '82s': .474,
    # -- Suited 7x --
    '76s': .520, '75s': .506, '74s': .491, '73s': .478, '72s': .466,
    # -- Suited 6x --
    '65s': .508, '64s': .494, '63s': .479, '62s': .468,
    # -- Suited 5x --
    '54s': .496, '53s': .481, '52s': .470,
    # -- Suited 4-2 --
    '43s': .472, '42s': .461, '32s': .454,
    # -- Offsuit Ax --
    'AKo': .654, 'AQo': .645, 'AJo': .636, 'ATo': .627, 'A9o': .605,
    'A8o': .598, 'A7o': .591, 'A6o': .582, 'A5o': .582, 'A4o': .573,
    'A3o': .566, 'A2o': .560,
    # -- Offsuit Kx --
    'KQo': .614, 'KJo': .606, 'KTo': .598, 'K9o': .580, 'K8o': .562,
    'K7o': .554, 'K6o': .545, 'K5o': .536, 'K4o': .527, 'K3o': .520,
    'K2o': .514,
    # -- Offsuit Qx --
    'QJo': .584, 'QTo': .578, 'Q9o': .557, 'Q8o': .540, 'Q7o': .529,
    'Q6o': .521, 'Q5o': .510, 'Q4o': .501, 'Q3o': .495, 'Q2o': .488,
    # -- Offsuit Jx --
    'JTo': .564, 'J9o': .547, 'J8o': .529, 'J7o': .516, 'J6o': .504,
    'J5o': .494, 'J4o': .485, 'J3o': .478, 'J2o': .472,
    # -- Offsuit Tx --
    'T9o': .545, 'T8o': .528, 'T7o': .512, 'T6o': .497, 'T5o': .484,
    'T4o': .475, 'T3o': .467, 'T2o': .462,
    # -- Offsuit 9x --
    '98o': .523, '97o': .509, '96o': .491, '95o': .476, '94o': .463,
    '93o': .455, '92o': .449,
    # -- Offsuit 8x --
    '87o': .509, '86o': .493, '85o': .475, '84o': .459, '83o': .446,
    '82o': .439,
    # -- Offsuit 7x --
    '76o': .494, '75o': .478, '74o': .460, '73o': .445, '72o': .431,
    # -- Offsuit 6x --
    '65o': .480, '64o': .464, '63o': .447, '62o': .434,
    # -- Offsuit 5x --
    '54o': .468, '53o': .451, '52o': .438,
    # -- Offsuit 4-2 --
    '43o': .441, '42o': .428, '32o': .421,
}

# ============================================================
#  HELPER: hand key
# ============================================================
def hand_key(c1: str, c2: str) -> str:
    '''Convert two card strings (e.g. "Ah","Kd") → canonical key like "AKo".'''
    r1, s1 = c1[0], c1[1]
    r2, s2 = c2[0], c2[1]
    i1, i2 = RANK_VAL[r1], RANK_VAL[r2]
    if i1 < i2:                       # ensure high card first
        r1, r2 = r2, r1
        s1, s2 = s2, s1
    if r1 == r2:
        return r1 + r2               # pair
    suffix = 's' if s1 == s2 else 'o'
    return r1 + r2 + suffix

# ============================================================
#  HELPER: Monte Carlo equity
# ============================================================
def mc_equity(my_hand, board, opp_revealed=None, n_iters=150):
    '''
    Estimate win probability via Monte Carlo.
    Uses revealed opponent cards as hard constraints.
    Returns float in [0, 1].
    '''
    opp_revealed = opp_revealed or []

    my_cards  = [_c(s) for s in my_hand]
    brd_cards = [_c(s) for s in board]
    opp_known = [_c(s) for s in opp_revealed]

    used = set(my_hand + board + opp_revealed)
    remaining = [_c(s) for s in ALL_CARD_STRS if s not in used]

    need_opp   = 2 - len(opp_known)
    need_board = 5 - len(brd_cards)
    need_total = need_opp + need_board
    N = len(remaining)

    if need_total <= 0 or N < need_total:
        # Edge case: everything is known — just evaluate
        my_score  = eval7.evaluate(my_cards + brd_cards)
        opp_score = eval7.evaluate(opp_known + brd_cards)
        if my_score > opp_score:
            return 1.0
        elif my_score == opp_score:
            return 0.5
        return 0.0

    wins = 0.0
    for _ in range(n_iters):
        idxs = random.sample(range(N), need_total)
        opp_h = opp_known + [remaining[idxs[i]] for i in range(need_opp)]
        full_b = brd_cards + [remaining[idxs[need_opp + j]] for j in range(need_board)]
        my_score  = eval7.evaluate(my_cards + full_b)
        opp_score = eval7.evaluate(opp_h + full_b)
        if my_score > opp_score:
            wins += 1.0
        elif my_score == opp_score:
            wins += 0.5
    return wins / n_iters

# ============================================================
#  HELPER: deterministic hand strength on river
# ============================================================
def river_strength(my_hand, board):
    '''
    On the river all 5 community cards are out.
    Estimate equity by exhaustively sampling opponent hands.
    Uses ~150 random opponent pairs for speed.
    '''
    my_cards = [_c(s) for s in my_hand]
    brd_cards = [_c(s) for s in board]
    used = set(my_hand + board)
    remaining = [_c(s) for s in ALL_CARD_STRS if s not in used]
    N = len(remaining)

    my_score = eval7.evaluate(my_cards + brd_cards)
    wins = 0.0
    total = 0

    sample_size = min(150, N * (N - 1) // 2)
    for _ in range(sample_size):
        i, j = random.sample(range(N), 2)
        opp_score = eval7.evaluate([remaining[i], remaining[j]] + brd_cards)
        if my_score > opp_score:
            wins += 1.0
        elif my_score == opp_score:
            wins += 0.5
        total += 1
    return wins / total if total > 0 else 0.5

# ============================================================
#  OPPONENT MODEL
# ============================================================
class OpponentModel:
    '''Tracks opponent tendencies across hands.'''

    def __init__(self):
        self.hands_played = 0

        # Auction
        self.opp_bids = []           # estimated opponent bid amounts

        # Fold tracking
        self.opp_folds = 0           # hands where opponent folded
        self.opp_folds_to_raise = 0  # folded when facing a raise
        self.times_we_raised = 0     # times we raised (denominator)

        # Showdown data
        self.showdown_hands = []     # opponent's revealed 2-card hands

        # Aggression: count of opp raises/bets we've seen
        self.opp_raise_count = 0
        self.opp_call_count  = 0
        self.opp_check_count = 0

    # ----- derived stats -----
    @property
    def fold_rate(self):
        return self.opp_folds / max(self.hands_played, 1)

    @property
    def fold_to_raise_rate(self):
        return self.opp_folds_to_raise / max(self.times_we_raised, 1)

    @property
    def aggression(self):
        '''> 1 means aggressive, < 1 means passive.'''
        denom = max(self.opp_call_count + self.opp_check_count, 1)
        return self.opp_raise_count / denom

    @property
    def avg_bid(self):
        return sum(self.opp_bids) / len(self.opp_bids) if self.opp_bids else 50.0

    @property
    def bid_std(self):
        if len(self.opp_bids) < 2:
            return 50.0
        m = self.avg_bid
        var = sum((b - m) ** 2 for b in self.opp_bids) / len(self.opp_bids)
        return math.sqrt(var)

    def estimate_opp_bid_upper(self, percentile=0.80):
        '''Estimate opponent's bid at given percentile.'''
        if len(self.opp_bids) < 5:
            return 60  # prior
        sorted_bids = sorted(self.opp_bids)
        idx = min(int(len(sorted_bids) * percentile), len(sorted_bids) - 1)
        return sorted_bids[idx]


# ============================================================
#  PLAYER
# ============================================================
class Player(BaseBot):

    def __init__(self):
        self.opp = OpponentModel()

        # Per-hand tracking
        self.pre_auction_my_chips = 0
        self.pre_auction_opp_chips = 0
        self.my_last_bid = 0
        self.i_raised_this_hand = False
        self.opp_raised_this_street = False

        # Phase thresholds
        self.EXPLORE_END    = 60
        self.CALIBRATE_END  = 160

    # --------------------------------------------------------
    #  HAND LIFECYCLE
    # --------------------------------------------------------
    def on_hand_start(self, game_info: GameInfo, current_state: PokerState):
        self.i_raised_this_hand = False
        self.opp_raised_this_street = False
        self.pre_auction_my_chips  = current_state.my_chips
        self.pre_auction_opp_chips = current_state.opp_chips
        self.my_last_bid = 0


    def on_hand_end(self, game_info: GameInfo, current_state: PokerState):
        self.opp.hands_played += 1
        payoff = current_state.payoff

        # Detect showdown vs fold
        opp_cards = current_state.opp_revealed_cards
        showdown = len(opp_cards) == 2

        if showdown:
            self.opp.showdown_hands.append(opp_cards)
        elif payoff > 0:
            # We won without showdown → opponent folded
            self.opp.opp_folds += 1
            if self.i_raised_this_hand:
                self.opp.opp_folds_to_raise += 1

    # --------------------------------------------------------
    #  MAIN DECISION
    # --------------------------------------------------------
    def get_move(self, game_info: GameInfo, current_state: PokerState):
        street = current_state.street
        time_left = game_info.time_bank
        rd = game_info.round_num

        # ---- AUCTION ----
        if street == 'auction':
            return self._auction(current_state, rd)

        # ---- PREFLOP ----
        if street == 'pre-flop':
            return self._preflop(current_state, rd)

        # ---- POSTFLOP (flop / turn / river) ----
        return self._postflop(current_state, rd, time_left)

    # --------------------------------------------------------
    #  PREFLOP STRATEGY
    # --------------------------------------------------------
    def _preflop(self, s, rd):
        key = hand_key(s.my_hand[0], s.my_hand[1])
        strength = PREFLOP_EQUITY.get(key, 0.50)

        # Adaptive thresholds based on opponent model
        fold_thresh  = 0.44
        raise_thresh = 0.58
        reraise_thresh = 0.68

        # Exploit passive opponents (fold a lot)
        if rd > self.EXPLORE_END and self.opp.fold_rate > 0.45:
            raise_thresh -= 0.06   # raise lighter to steal
            fold_thresh  -= 0.04

        # Exploit aggressive opponents
        if rd > self.EXPLORE_END and self.opp.aggression > 1.8:
            # Tighten up, trap more
            raise_thresh += 0.04
            fold_thresh  += 0.03

        cost = s.cost_to_call
        pot = s.pot

        # Facing a raise (cost_to_call > 0 and we need to act)
        if cost > 0 and s.can_act(ActionCall):
            pot_odds = cost / (pot + cost) if (pot + cost) > 0 else 1.0
            
            # Use raw equity check vs pot odds for calling
            # We add a small buffer (0.02) to avoid thin calls, 
            # but we use fold_thresh as a floor for safety.
            call_req = max(pot_odds - 0.02, fold_thresh - 0.05)

            # --- NIT FILTER (New) ---
            # If they jam or raise huge, we need a monster.
            # Ac Tc is ~0.65. JJ is ~0.77. QQ is ~0.80.
            if cost > 1500:
                if strength < 0.78: return ActionFold() # Need QQ+, AKs
            elif cost > 400:
                if strength < 0.68: return ActionFold() # Need TT+, AQs+
            
            if strength >= reraise_thresh and s.can_act(ActionRaise):
                mn, mx = s.raise_bounds
                raise_amt = min(mx, mn + int((mx - mn) * 0.4))
                self.i_raised_this_hand = True
                self.opp.times_we_raised += 1
                return ActionRaise(raise_amt)
            elif strength >= call_req:
                return ActionCall()
            else:
                return ActionFold()

        # No bet to face — open raise
        if strength >= raise_thresh and s.can_act(ActionRaise):
            mn, mx = s.raise_bounds
            # Extract max value from premium preflop hands (was 0.55, now up to 0.75)
            frac = 0.70 if strength >= 0.75 else 0.55
            size = mn + int((mx - mn) * frac)
            size = min(size, mx)
            self.i_raised_this_hand = True
            self.opp.times_we_raised += 1
            return ActionRaise(size)
        if s.can_act(ActionCheck):
            return ActionCheck()
        if s.can_act(ActionCall):
            return ActionCall()
        return ActionFold()

    # --------------------------------------------------------
    #  AUCTION STRATEGY
    # --------------------------------------------------------
    def _auction(self, s, rd):
        # Save state for opp bid estimation later
        self.pre_auction_my_chips  = s.my_chips
        self.pre_auction_opp_chips = s.opp_chips

        key = hand_key(s.my_hand[0], s.my_hand[1])
        strength = PREFLOP_EQUITY.get(key, 0.50)

        # Information value heuristic:
        # - Very strong hands (>0.75) gain little from info → bid low
        # - Very weak hands (<0.40) won't win anyway → bid low
        # Monsters (AA/KK/QQ type) don't need much info
        if strength > 0.81:
            info_value = 0.015  # minimal bid
        elif strength > 0.72 or strength < 0.38:
            info_value = 0.02
        elif 0.50 <= strength <= 0.68:
            info_value = 0.05 
        else:
            info_value = 0.03 

        # Base bid as fraction of chips
        base_bid = int(info_value * s.my_chips)

        # Phase 1 (explore): bid conservatively to gather bid data cheaply
        if rd <= self.EXPLORE_END:
            bid = max(1, base_bid)

        # Phase 2-3: exploit opponent bid pattern precisely
        else:
            avg = self.opp.avg_bid
            std = self.opp.bid_std

            if avg < 3:
                # Opponent barely bids → bid 1 to win free info
                bid = 1
            elif avg > s.my_chips * 0.25:
                # Opponent overbids → don't compete, save chips
                bid = 0
            else:
                # Bid JUST above their typical amount (winner pays LOSER's bid)
                # We want to win the info but pay as little as possible
                # Tighter target: avg + 0.5*std instead of avg + 0.8*std
                # sniper bid: beat their average just enough to win the info
                target = int(avg + 0.05 * std)
                bid = max(1, min(target, base_bid))

        # Anti-exploitation: add noise (±10% in explore, ±15% later)
        noise_range = 0.10 if rd <= self.EXPLORE_END else 0.15
        noise = random.uniform(1.0 - noise_range, 1.0 + noise_range)
        bid = int(bid * noise)

        # Clamp
        bid = max(0, min(bid, s.my_chips))
        self.my_last_bid = bid
        return ActionBid(bid)

    # --------------------------------------------------------
    #  POSTFLOP STRATEGY (flop / turn / river)
    # --------------------------------------------------------
    def _postflop(self, s, rd, time_left):
        board = s.board
        opp_rev = s.opp_revealed_cards if s.opp_revealed_cards else []

        # Track opponent chip changes after auction (estimate their bid)
        if s.street == 'turn' and len(self.opp.opp_bids) < rd:
            self._estimate_opp_bid(s)

        # Infer opponent's action this street
        if s.cost_to_call > 0:
            self.opp.opp_raise_count += 1
            self.opp_raised_this_street = True

        # ---- Equity Calculation ----
        if s.street == 'river':
            # River: can do near-exact calculation
            if opp_rev and len(opp_rev) >= 1:
                equity = mc_equity(s.my_hand, board, opp_rev, n_iters=150)
            else:
                equity = river_strength(s.my_hand, board)
        else:
            # Flop / Turn: Monte Carlo with time budget
            if time_left > 10.0:
                iters = 150
            elif time_left > 6.0:
                iters = 80
            elif time_left > 3.0:
                iters = 40
            else:
                iters = 0   # emergency fast path

            if iters > 0:
                equity = mc_equity(s.my_hand, board, opp_rev, n_iters=iters)
            else:
                equity = self._fast_equity(s)

        # Map current strength for the decision engine
        my_cards = [_c(c) for c in s.my_hand]
        brd = [_c(c) for c in s.board]
        made_score = eval7.evaluate(my_cards + brd)
        made_type = made_score >> 24

        # ---- Decision ----
        return self._make_postflop_decision(s, equity, rd, made_type)

    def _estimate_opp_bid(self, s):
        '''Infer opponent's auction bid from chip changes.'''
        opp_rev = s.opp_revealed_cards if s.opp_revealed_cards else []
        my_loss  = self.pre_auction_my_chips - s.my_chips
        opp_loss = self.pre_auction_opp_chips - s.opp_chips

        if len(opp_rev) >= 1:
            # We got a revealed card → we won or tied
            if my_loss == self.my_last_bid:
                # Tie: both paid own bid → opp_bid == my_bid
                self.opp.opp_bids.append(self.my_last_bid)
            else:
                # We won: we paid opp's bid
                self.opp.opp_bids.append(max(0, my_loss))
        else:
            # We lost: we paid nothing, opp paid our bid
            # opp_bid > my_bid but exact value unknown
            # Conservative estimate
            self.opp.opp_bids.append(self.my_last_bid + 10)

    def _fast_equity(self, s):
        '''Emergency fast equity using eval7 current hand rank.'''
        if not s.board:
            key = hand_key(s.my_hand[0], s.my_hand[1])
            return PREFLOP_EQUITY.get(key, 0.50)
        # Use current made-hand strength as rough proxy
        my_cards = [_c(c) for c in s.my_hand]
        brd = [_c(c) for c in s.board]
        score = eval7.evaluate(my_cards + brd)
        # Normalize score to rough equity (eval7 scores range ~0 to ~500M)
        # Top pair ≈ 0.55, two pair ≈ 0.70, trips ≈ 0.80, straight+ ≈ 0.90
        # This is a rough heuristic
        hand_type = score >> 24  # top bits indicate hand category
        # eval7 hand types: 0=high card, 1=pair, 2=two pair, 3=trips,
        #                    4=straight, 5=flush, 6=full house, 7=quads, 8=str flush
        equity_map = {0: 0.35, 1: 0.54, 2: 0.72, 3: 0.84,
                      4: 0.90, 5: 0.92, 6: 0.96, 7: 0.99, 8: 0.999}
        return equity_map.get(hand_type, 0.45)

    def _make_postflop_decision(self, s, equity, rd, made_type):
        '''Unified postflop decision logic.'''
        pot = s.pot
        cost = s.cost_to_call

        # ---- Facing a bet/raise ----
        if cost > 0 and s.can_act(ActionCall):
            pot_odds = cost / (pot + cost) if (pot + cost) > 0 else 1.0

            # Adjust call threshold based on opponent model
            # Key fix: we were calling too much (42.9% of actions).
            # Add a +0.05 baseline tightening on all calls.
            call_adjust = 0.06 # Slightly tighter base
            if s.street == 'river':
                call_adjust = 0.15 
                if made_type == 0:  # NO PAIR filter 
                    call_adjust += 0.25 # Extreme skepticism for river high-card calls
                elif made_type == 1: # Weak pair penalty
                    call_adjust += 0.08
            
            # RANGE AWARENESS: Larger bets imply stronger ranges.
            # If bet > pot, we need much more equity.
            bet_ratio = cost / pot if pot > 0 else 1.0
            size_premium = 0.15 * min(bet_ratio, 2.0)
            
            if rd > self.EXPLORE_END:
                # Against aggressive opponents: loosen slightly (they bluff more)
                if self.opp.aggression > 1.5:
                    call_adjust -= 0.04 
                elif self.opp.aggression < 0.6:
                    call_adjust += 0.08 

            call_threshold = pot_odds + call_adjust + size_premium

            # RIVER BLUFF CATCHER PROTECTION
            # If they bet big on river and we have only 1 pair or less, just FOLD.
            if s.street == 'river' and bet_ratio > 0.8 and made_type < 2:
                if equity < 0.88: # Unless our MC is extremely certain
                    return ActionFold()

            # Strong hand → raise back (3-bet / check-raise)
            if equity > 0.72 and s.can_act(ActionRaise):
                mn, mx = s.raise_bounds
                # Size bigger on later streets to build pot with made hands
                frac = 0.65 if s.street == 'river' else 0.55
                raise_amt = min(mx, mn + int((mx - mn) * frac))
                self.i_raised_this_hand = True
                self.opp.times_we_raised += 1
                return ActionRaise(raise_amt)

            # Semi-bluff raise: only when we have meaningful equity AND
            # opponent has shown they'll fold (don't semi-bluff calling stations)
            semi_bluff_ok = (rd > self.EXPLORE_END and
                             self.opp.fold_to_raise_rate > 0.40 and
                             random.random() < 0.20)
            if equity > 0.54 and equity < 0.65 and semi_bluff_ok:
                if s.can_act(ActionRaise):
                    mn, mx = s.raise_bounds
                    self.i_raised_this_hand = True
                    self.opp.times_we_raised += 1
                    return ActionRaise(mn)

            # Call only if equity clearly justifies the price
            if equity >= call_threshold:
                return ActionCall()

            return ActionFold()

        # ---- No bet to face (we can check or bet) ----
        # Value bet strong hands — bigger sizing (0.55 → 0.65 on river)
        if equity > 0.65 and s.can_act(ActionRaise):
            mn, mx = s.raise_bounds
            if s.street == 'river':
                # River: polarize — bet big for value or to bluff
                frac = 0.65
            elif rd > self.EXPLORE_END and self.opp.fold_to_raise_rate > 0.50:
                frac = 0.60  # large bet vs foldy opponents
            else:
                frac = 0.50  # standard 1/2 pot sizing (was 0.40)
            raise_amt = min(mx, mn + int((mx - mn) * frac))
            self.i_raised_this_hand = True
            self.opp.times_we_raised += 1
            return ActionRaise(raise_amt)

        # Bluff with weak hands: only when we have fold equity data AND
        # on non-river streets (bluffing river vs unknown opponent is -EV)
        if equity < 0.33 and s.street != 'river' and random.random() < 0.12:
            if rd > self.CALIBRATE_END and self.opp.fold_to_raise_rate > 0.60:
                if s.can_act(ActionRaise):
                    mn, mx = s.raise_bounds
                    self.i_raised_this_hand = True
                    self.opp.times_we_raised += 1
                    return ActionRaise(mn)

        # Medium hands: bet for thin value / balance but less frequently than before
        if 0.55 < equity < 0.65 and random.random() < 0.25:
            if s.can_act(ActionRaise):
                mn, _ = s.raise_bounds
                self.i_raised_this_hand = True
                self.opp.times_we_raised += 1
                return ActionRaise(mn)

        if s.can_act(ActionCheck):
            return ActionCheck()
        if s.can_act(ActionCall):
            return ActionCall()
        return ActionFold()


# ============================================================
if __name__ == '__main__':
    run_bot(Player(), parse_args())

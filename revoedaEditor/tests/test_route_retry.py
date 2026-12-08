# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA
# Copyright (c) 2026 carrierprincess

"""Route All's second tries: which nets are moved, and what is put back."""

import revoedaEditor.gui.layoutRoute as lroute


class Board:
    """Nets on a board where some pairs cannot both be routed unless the
    blocked one goes first."""

    def __init__(self, routed, passes):
        self.routed = list(routed)
        self.passes = set(passes)  # (net, moved): the swap that works
        self.log = []

    def near(self, net):
        return list(self.routed)

    def swap(self, net, other):
        self.log.append(("swap", net, other))
        self.routed.remove(other)
        if (net, other) in self.passes:
            self.routed += [net, other]
            return True
        return False

    def mark(self):
        return list(self.routed)

    def back(self, before):
        self.log.append(("back", tuple(before)))
        self.routed = list(before)


def test_the_nearest_net_that_makes_room_is_moved_and_the_rest_put_back():
    board = Board(["a", "b", "c"], {("x", "b")})
    assert lroute.retryBlocked(["x"], board.near, board.swap, board.mark, board.back) \
        == [("x", "b")]
    assert board.log == [("swap", "x", "a"), ("back", ("a", "b", "c")), ("swap", "x", "b")]
    assert sorted(board.routed) == ["a", "b", "c", "x"]


def test_a_net_nothing_makes_room_for_stays_blocked_and_the_board_is_unchanged():
    board = Board(["a", "b"], set())
    assert lroute.retryBlocked(["x"], board.near, board.swap, board.mark, board.back) == []
    assert board.routed == ["a", "b"]


def test_only_so_many_nets_are_tried_and_a_moved_net_is_not_moved_twice():
    board = Board(["a", "b", "c"], {("x", "c"), ("y", "a"), ("y", "b")})
    assert lroute.retryBlocked(["x"], board.near, board.swap, board.mark, board.back, 2) == []
    board = Board(["a", "b", "c"], {("x", "a"), ("y", "a"), ("y", "b")})
    solved = lroute.retryBlocked(["x", "y"], board.near, board.swap, board.mark, board.back)
    assert solved == [("x", "a"), ("y", "b")]

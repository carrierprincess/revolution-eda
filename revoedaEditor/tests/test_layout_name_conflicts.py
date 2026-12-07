"""A net that carries several names is reported once."""

from revoedaEditor.connectivity import summarizeNameConflicts


def message(net, other):
    return f"Layout net name conflict on '{net}': anchor '{other}' also lands on the same net"


def test_each_net_gets_one_line_listing_its_other_names():
    lines = summarizeNameConflicts([message("VGND", "uo_out[1]"), message("VGND", "uo_out[2]"),
                                    message("VGND", "uo_out[1]"), message("a", "b")])

    assert lines == ["Layout net 'VGND' also carries the names 'uo_out[1]', 'uo_out[2]'",
                     "Layout net 'a' also carries the name 'b'"]


def test_a_long_list_of_names_is_cut_short():
    lines = summarizeNameConflicts([message("VGND", f"uio_oe[{i}]") for i in range(8)], shown=3)

    assert lines == ["Layout net 'VGND' also carries the names 'uio_oe[0]', 'uio_oe[1]', "
                     "'uio_oe[2]' and 5 more"]


def test_other_messages_pass_through_once_and_nothing_gives_nothing():
    assert summarizeNameConflicts(["something else", "something else"]) == ["something else"]
    assert summarizeNameConflicts([]) == []

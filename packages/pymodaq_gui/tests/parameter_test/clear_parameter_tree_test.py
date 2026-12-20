"""A ParameterTree emptied with clear_parameter_tree: its items no longer follow their parameters"""
from pymodaq_gui.parameter import Parameter, ParameterTree
from pymodaq_gui.parameter.utils import clear_parameter_tree


def _shown_in(item, tree) -> bool:
    try:
        return item.treeWidget() is tree
    except RuntimeError:  # an item of the emptied tree, deleted
        return False


def group():
    return Parameter.create(name='settings', type='group', children=[
        {'name': 'devices', 'type': 'group', 'children': [{'name': 'x', 'type': 'float', 'value': 1.}]}])


def test_a_parameter_changed_after_its_tree_was_emptied_reaches_no_item(qtbot):
    tree = ParameterTree()
    qtbot.addWidget(tree)
    old = group()
    tree.setParameters(old, showTop=False)
    assert old.child('devices').items  # shown

    clear_parameter_tree(tree)
    tree.setParameters(group(), showTop=False)
    old.child('devices').addChild({'name': 'y', 'type': 'float', 'value': 2.})  # used to reach a deleted item
    old.child('devices', 'x').setValue(3.)
    old.child('devices').removeChild(old.child('devices', 'x'))
    assert tree.invisibleRootItem().childCount() == 1


def test_the_items_shown_still_follow(qtbot):
    tree = ParameterTree()
    qtbot.addWidget(tree)
    params = group()
    tree.setParameters(params, showTop=False)
    clear_parameter_tree(tree)
    tree.setParameters(params, showTop=False)  # shown again: new items
    params.child('devices', 'x').setValue(5.)
    [x_item] = [item for item in params.child('devices', 'x').items if _shown_in(item, tree)]
    assert x_item.widget.value() == 5.

# SPDX-License-Identifier: MPL-2.0
#
# RevoEDA — Independent fork of Revolution EDA
# Copyright (c) 2024-2026 Revolution Semiconductor

import os
import pathlib
from pathlib import Path

from PySide6.QtCore import (Signal, Qt, QModelIndex)
from PySide6.QtGui import (
    QPainter,
    QStandardItemModel,
    QStandardItem,
    QBrush,
    QColor,
    QPen,
    QPixmap,
    QImage,
)
from PySide6.QtWidgets import (QTableView, QStyledItemDelegate,
                               QStyle, QHeaderView)

import revoedaEditor.common.layoutShapes as lshp
from revoedaEditor.backend.pdkLoader import lazyPDKModule

fabproc = lazyPDKModule('process')
laylyr = lazyPDKModule('layoutLayers')


SWATCH_PEN_ROLE = Qt.UserRole + 20


class layerDataModel(QStandardItemModel):
    _pixmap_cache = {}

    def __init__(self, data: list):
        super().__init__()
        self._data = data or []
        self.setColumnCount(5)  # Set the number of columns

        # Set the headers for the columns
        self.setHeaderData(0, Qt.Orientation.Horizontal, "")
        self.setHeaderData(1, Qt.Orientation.Horizontal, "Layer")
        self.setHeaderData(2, Qt.Orientation.Horizontal, "Purp.")
        self.setHeaderData(3, Qt.Orientation.Horizontal, "V")
        self.setHeaderData(4, Qt.Orientation.Horizontal, "S")

        for row, layer in enumerate(self._data):
            self.insertRow(row)
            # bitmap = QBitmap.fromImage(QPixmap(layer.btexture).scaled(5, 5).toImage())
            revoeda_pdk_path = os.environ.get("REVOEDA_PDK_PATH", None)
            if revoeda_pdk_path is None:
                revoeda_pdk_pathobj = Path(__file__).parents[2].joinpath(
                    "defaultPDK")
            else:
                revoeda_pdk_pathobj = pathlib.Path(revoeda_pdk_path)

            texturePath = revoeda_pdk_pathobj.joinpath(layer.btexture)
            # the same tile the layout is filled with
            _pixmap = lshp.textureCache.getCachedPixmap(texturePath, layer.bcolor, forCanvas=False)
            brush = QBrush(QColor('black'))
            brush.setTexture(_pixmap)
            item = QStandardItem()
            item.setBackground(brush)
            # the swatch is drawn as a shape of this layer: fill plus outline
            item.setData(QPen(layer.pcolor, 1.5, layer.pstyle), SWATCH_PEN_ROLE)
            item.setEditable(False)
            self.setItem(row, 0, item)
            nameItem = QStandardItem(layer.name)
            nameItem.setEditable(False)
            self.setItem(row, 1, nameItem)
            purposeItem = QStandardItem(layer.purpose)
            purposeItem.setEditable(False)
            self.setItem(row, 2, purposeItem)
            item = QStandardItem()
            item.setCheckable(True)
            item.setCheckState(Qt.CheckState.Checked if layer.visible else Qt.CheckState.Unchecked)
            self.setItem(row, 3, item)
            item = QStandardItem()
            item.setCheckable(True)
            item.setCheckState(Qt.CheckState.Checked if layer.selectable else Qt.CheckState.Unchecked)
            self.setItem(row, 4, item)

    def createData(self, layerlist: list) -> list:
        [
            self._data.append(
                (
                    layer.name,
                    layer.visible,
                    layer.selectable,
                    layer.btexture,
                    layer.bcolor,
                )
            )
            for layer in layerlist
        ]


class TextureDelegate(QStyledItemDelegate):
    """Draws a layer's swatch as a small shape on the layout canvas: the
    layer's fill inside its own outline, so layers that are only an outline
    in the layout are still told apart here."""

    CANVAS = QColor(4, 6, 10)

    def paint(self, painter, option, index):
        if index.column() != 0:
            super().paint(painter, option, index)
            return
        painter.save()
        painter.fillRect(option.rect, self.CANVAS)
        shape = option.rect.adjusted(4, 4, -4, -4)
        brush = index.data(Qt.BackgroundRole)
        if brush:
            painter.setBrushOrigin(shape.topLeft())
            painter.fillRect(shape, brush)
        pen = index.data(SWATCH_PEN_ROLE)
        if pen is not None:
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(shape)
        if option.state & QStyle.State_Selected:
            selectionColor = option.palette.highlight().color()
            painter.setPen(QPen(selectionColor, 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(option.rect.adjusted(1, 1, -1, -1))
        painter.restore()


class layerViewTable(QTableView):
    columnTexture = 0
    columnName = 1
    columnPurpose = 2
    columnVisible = 3
    columnSelectable = 4

    dataSelected = Signal(str, str)
    layerSelectable = Signal(str, str, bool)
    layerVisible = Signal(str, str, bool)

    def __init__(self, parent=None, model: layerDataModel = None):
        super().__init__(parent)
        self._model = model
        self.parent = parent
        self.layoutScene = self.parent.scene
        self.setModel(self._model)

        self.setupUi()
        self.connectSignals()

    def setupUi(self):
        """Initialize UI components"""
        self.selectedRow: int = -1
        self.resizeColumnsToContents()
        self.setShowGrid(False)
        self.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QTableView.SelectionMode.SingleSelection)
        self.setSortingEnabled(True)
        self.verticalHeader().setVisible(False)
        # Set custom delegate for texture column
        self.setItemDelegateForColumn(self.columnTexture, TextureDelegate(self))

    def connectSignals(self):
        """Connect signal handlers"""
        self._model.dataChanged.connect(self.onDataChanged)
        self.clicked.connect(self.onClicked)

    def getLayerInfo(self, row: int) -> tuple[str, str]:
        """Helper method to get layer name and purpose"""
        return (
            self._model.item(row, self.columnName).text(),
            self._model.item(row, self.columnPurpose).text()
        )

    def onDataChanged(self, topLeft: QModelIndex, bottomRight: QModelIndex, roles: list):
        if Qt.ItemDataRole.CheckStateRole not in roles:
            return

        row, column = topLeft.row(), topLeft.column()
        item = self._model.item(row, column)
        isChecked = item.checkState() == Qt.CheckState.Checked
        layerName, layerPurpose = self.getLayerInfo(row)

        if column == self.columnSelectable:
            self.layerSelectable.emit(layerName, layerPurpose, isChecked)
        elif column == self.columnVisible:
            self.layerVisible.emit(layerName, layerPurpose, isChecked)

    def onClicked(self, index):
        """Handle mouse clicks on the table"""
        # The index comes from the view's current model which may be a proxy.
        # Map through the proxy (if any) to get the source-model row.
        sourceIndex = index
        proxyModel = self.model()
        if hasattr(proxyModel, "mapToSource"):
            sourceIndex = proxyModel.mapToSource(index)
        row = sourceIndex.row()

        # Get layer info and emit selection
        layerName, layerPurpose = self.getLayerInfo(row)
        self.dataSelected.emit(layerName, layerPurpose)

    def onSelectionChanged(self, selected, deselected):
        if selected.indexes():
            indices = selected.indexes()
            # Get the first selected index to determine the row
            firstIndex = indices[0]
            # Map through proxy model if present
            proxyModel = self.model()
            if hasattr(proxyModel, "mapToSource"):
                firstIndex = proxyModel.mapToSource(firstIndex)
            row = firstIndex.row()
            
            # Get the layer name and purpose from the correct columns
            layerNameIndex = self._model.index(row, self.columnName)
            layerPurposeIndex = self._model.index(row, self.columnPurpose)
            
            layerName = self._model.data(layerNameIndex)
            layerPurpose = self._model.data(layerPurposeIndex)
            
            self.dataSelected.emit(layerName, layerPurpose)

    def updateAllLayers(self, visible: bool = None, selectable: bool = None):
        """Helper method to update all layers' visibility or selectability"""
        if visible is not None:
            state, column = Qt.CheckState.Checked if visible else Qt.CheckState.Unchecked, self.columnVisible
            for layer in laylyr.pdkAllLayers:
                layer.visible = visible
        else:
            state, column = Qt.CheckState.Checked if selectable else Qt.CheckState.Unchecked, self.columnSelectable
            for layer in laylyr.pdkAllLayers:
                layer.selectable = selectable
            # Update scene items selectability
            pinLabels = self.layoutScene.pinLabelItems()
            for item in self.layoutScene.items():
                if item.parentItem() is None and hasattr(item, 'layer'):
                    item.setEnabled(
                        selectable
                        and self.layoutScene.objectSelectable(item, pinLabels)
                    )

        for row in range(self._model.rowCount()):
            self._model.item(row, column).setCheckState(state)

    def noLayersVisible(self):
        self.updateAllLayers(visible=False)

    def allLayersVisible(self):
        self.updateAllLayers(visible=True)

    def noLayersSelectable(self):
        self.updateAllLayers(selectable=False)

    def allLayersSelectable(self):
        self.updateAllLayers(selectable=True)


class objectsFilterModel(QStandardItemModel):
    """Model backing the objects filter table: one row per object category
    with visible (V) and selectable (S) checkboxes."""

    columnName = 0
    columnVisible = 1
    columnSelectable = 2

    def __init__(self, categories: list[str]):
        super().__init__()
        self.setColumnCount(3)
        self.setHeaderData(self.columnName, Qt.Orientation.Horizontal, "Object")
        self.setHeaderData(self.columnVisible, Qt.Orientation.Horizontal, "V")
        self.setHeaderData(self.columnSelectable, Qt.Orientation.Horizontal, "S")

        for row, category in enumerate(categories):
            self.insertRow(row)
            nameItem = QStandardItem(category)
            nameItem.setEditable(False)
            self.setItem(row, self.columnName, nameItem)
            for column in (self.columnVisible, self.columnSelectable):
                item = QStandardItem()
                item.setCheckable(True)
                item.setEditable(False)
                item.setCheckState(Qt.CheckState.Checked)
                self.setItem(row, column, item)


class objectsFilterTable(QTableView):
    columnName = 0
    columnVisible = 1
    columnSelectable = 2

    objectVisible = Signal(str, bool)
    objectSelectable = Signal(str, bool)

    def __init__(self, parent=None, model: objectsFilterModel = None):
        super().__init__(parent)
        self._model = model
        self.setModel(self._model)
        self.setupUi()
        self._model.dataChanged.connect(self.onDataChanged)

    def setupUi(self):
        self.setShowGrid(False)
        self.setSelectionMode(QTableView.SelectionMode.NoSelection)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.verticalHeader().setVisible(False)
        header = self.horizontalHeader()
        header.setSectionResizeMode(self.columnName, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(
            self.columnVisible, QHeaderView.ResizeMode.ResizeToContents
        )
        header.setSectionResizeMode(
            self.columnSelectable, QHeaderView.ResizeMode.ResizeToContents
        )
        self.resizeRowsToContents()
        # Fix the height so the table does not steal space from the LSW.
        tableHeight = (
            header.sizeHint().height()
            + sum(self.rowHeight(row) for row in range(self._model.rowCount()))
            + 2 * self.frameWidth()
        )
        self.setFixedHeight(tableHeight)

    def onDataChanged(self, topLeft: QModelIndex, bottomRight: QModelIndex, roles: list):
        if Qt.ItemDataRole.CheckStateRole not in roles:
            return
        row, column = topLeft.row(), topLeft.column()
        isChecked = self._model.item(row, column).checkState() == Qt.CheckState.Checked
        category = self._model.item(row, self.columnName).text()
        if column == self.columnVisible:
            self.objectVisible.emit(category, isChecked)
        elif column == self.columnSelectable:
            self.objectSelectable.emit(category, isChecked)

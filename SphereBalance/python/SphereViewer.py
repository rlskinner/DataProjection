import numpy as np
import pyqtgraph as pg
import pyqtgraph.opengl as pgl
import OpenGL.GL as ogl
from PyQt6.QtWidgets import QAbstractItemView, QWidget
from PyQt6.QtCore import QModelIndex, Qt, QRect, QPoint
from PyQt6.QtGui import QVector3D
from scipy.spatial import SphericalVoronoi, ConvexHull, geometric_slerp

from SpherePointSet import SpherePointSet, SpherePointSetHistoryModel

@staticmethod
def Latitude_Longitude_to_XYZ(latitude, longitude):
    lat = np.radians(latitude)
    lon = np.radians(longitude)
    x = np.cos(lon) * np.sin(lat)
    y = np.sin(lon) * np.sin(lat)
    z = np.cos(lat)
    return x,y,z



class SphereViewer(QAbstractItemView):
    def __init__(self, parent: QWidget|None=None, model=None, *args, **kwargs):
        super().__init__(*args, parent, **kwargs)

        self._model = None
        self._selected_indices = set()
        self._point_items = {}  # Maps model indices to GLScatterPlotItem
        
        self._balancer = None

        # Widget hierarchy
        #   GLViewWidget
        #       [] GLScatterPlotItem (per point)
        #       GLAxisItem
        #       SphereWireframeItem
        #       
   
        self._glView = pgl.GLViewWidget(rotationMethod='euler')
        self._glView.setCameraPosition(distance=3.0)
        self._glView.show()        

        # Add coordinate axis
        self._glView.addItem(pgl.GLAxisItem(size=QVector3D(1.5, 1.5, 1.5)))
        
        # Add sphere graphics
        self._glView.addItem(SphereWireframeItem())
        self._glView.addItem(SolidSphereItem())

        # Add point history visualizer
        self._point_history_item = PointHistoryItem()
        self._glView.addItem(self._point_history_item)
        
        # Add Voronoi diagram visualizer
        self._voronoi_item = SphereVoronoiItem()
        self._glView.addItem(self._voronoi_item)
        
        if model:
            self.setModel(model)
    
    def setBalancer(self, balancer):
        self._balancer = balancer
        self._point_history_item.set_position_history(balancer.get_position_history())
        self._voronoi_item.set_point_data_set(balancer.get_sphere_point_set())
        
    # QAbstractItemView required methods
    def setModel(self, model):
        """Set the model for this view"""
        if self._model:
            self._model.rowsInserted.disconnect(self._on_rows_inserted)
            self._model.rowsRemoved.disconnect(self._on_rows_removed)
            self._model.dataChanged.disconnect(self._on_data_changed)
            self._model.modelReset.disconnect(self._on_model_reset)
        
        self._model = model
        
        if model:
            model.rowsInserted.connect(self._on_rows_inserted)
            model.rowsRemoved.connect(self._on_rows_removed)
            model.dataChanged.connect(self._on_data_changed)
            model.modelReset.connect(self._on_model_reset)
            
            # Initial visualization
            self._refresh_view()
    
    def model(self):
        """Return the current model"""
        return self._model
    
    def visualRect(self, index):
        """Return the visual rect for a model index (always zero for 3D view)"""
        if not index.isValid():
            return QRect()
        return QRect()
    
    def scrollTo(self, index, hint=QAbstractItemView.ScrollHint.EnsureVisible):
        """Scroll to ensure index is visible (no-op for 3D view)"""
        pass
    
    def indexAt(self, point):
        """Get the model index at a screen point (ray casting in 3D)"""
        # For now, return invalid index - could be extended with ray casting
        return QModelIndex()
    
    def indexRegion(self, selection):
        """Get the region for a selection (no-op for 3D view)"""
        from PyQt6.QtGui import QRegion
        return QRegion()
    
    def horizontalOffset(self):
        """Return horizontal offset (not applicable for 3D)"""
        return 0
    
    def verticalOffset(self):
        """Return vertical offset (not applicable for 3D)"""
        return 0
    
    def isIndexHidden(self, index):
        """Check if index is hidden"""
        return False
    
    def moveCursor(self, cursorAction, modifiers):
        """Move cursor (not applicable for 3D)"""
        return QModelIndex()
    
    def setSelection(self, rect, command):
        """Set selection based on rect (simplified for 3D)"""
        pass
    
    # Model update handlers
    def _on_rows_inserted(self, parent, start, end):
        """Handle rows inserted in model"""
        if not self._model:
            return
        for row in range(start, end + 1):
            self._add_point_item_at_row(row)
    
    def _on_rows_removed(self, parent, start, end):
        """Handle rows removed from model"""
        for row in range(start, end + 1):
            self._remove_point_item_at_row(row)
    
    def _on_data_changed(self, topLeft, bottomRight, roles):
        """Handle data changed in model"""
        self._refresh_view()
    
    def _on_model_reset(self):
        """Handle model reset"""
        self._refresh_view()
    
    def _refresh_view(self):
        """Refresh the entire view from model"""
        if not self._model:
            return
        
        # Clear existing point items
        for row in self._point_items.keys():
            self._remove_point_item_at_row(row)
        self._point_items.clear()
        
        # Add points from model
        for row in range(self._model.rowCount()):
            self._add_point_item_at_row(row)
    
    def _add_point_item_at_row(self, row):
        """Add a visual item for a point at the given row"""
        if not self._model:
            return
        
        point = self._model.get_data_point(row)
        
        # Create scatter plot item for this point
        positions = np.array([point.position], dtype=np.float32)
        size = 0.1 # wish I knew what this size means
        color = (1.0, 1.0, 0.0, 1.0)  # Yellow by default
        
        scatter = pgl.GLScatterPlotItem(
            pos=positions,
            size=size,
            color=color,
            pxMode=False
        )
        
        self._glView.addItem(scatter)
        self._point_items[row] = scatter
        
            
    def _remove_point_item_at_row(self, row):
        """Remove the visual item for a point"""
        if row in self._point_items.keys():
            self._glView.removeItem(self._point_items[row])
    


class SphereWireframeItem(pgl.GLGraphicsItem.GLGraphicsItem):
    def __init__(self, 
                 parentItem: 'pgl.GLGraphicsItem.GLGraphicsItem' = None,
                 latitude_degree_increment=30,
                 longitude_degree_increment=30,
                 arc_degree_increment=5):
        super().__init__()

        # Vertices for the sphere wireframe, one line strip per array
        self._sphereLines = []

        # for each longitude
        sphere_line = 0
        for longitude in range(0, 360, longitude_degree_increment):
            self._sphereLines.append([])
            for latitude in range(0, 181, arc_degree_increment):
                x, y, z = Latitude_Longitude_to_XYZ(latitude, longitude)
                self._sphereLines[sphere_line].append([x, y, z])
            sphere_line += 1
        
        # for each latitude, but skip the poles
        for latitude in range(latitude_degree_increment, 180, latitude_degree_increment):
            self._sphereLines.append([])
            for longitude in range(0, 360, arc_degree_increment):
                x, y, z = Latitude_Longitude_to_XYZ(latitude, longitude)
                self._sphereLines[sphere_line].append([x, y, z])

            # duplicate the first point to close the Latitude loop
            self._sphereLines[sphere_line].append(self._sphereLines[sphere_line][0])
            sphere_line += 1
            



                # print(f"Vertex ({i}, {j}): {self.sphereMesh[i, j]}")

    def paint(self):
        # Old OpenGL code is deprecated!
        ogl.glMatrixMode(ogl.GL_MODELVIEW)
        ogl.glLoadMatrixf(self.modelViewMatrix().data())
        ogl.glMatrixMode(ogl.GL_PROJECTION)
        ogl.glLoadMatrixf(self.projectionMatrix().data())
        
        render_front_and_back = False
        if render_front_and_back:
            ogl.glDisable(ogl.GL_CULL_FACE)
            ogl.glLightModeli(ogl.GL_LIGHT_MODEL_TWO_SIDE, ogl.GL_TRUE)
            ogl.glMaterialfv(ogl.GL_BACK, ogl.GL_AMBIENT_AND_DIFFUSE, [1.0, 0.0, 0.0, 1.0])
            ogl.glMaterialfv(ogl.GL_FRONT, ogl.GL_AMBIENT_AND_DIFFUSE, [0.0, 1.0, 1.0, 1.0])
        else:
            ogl.glColor3f(0.0, 0.5, 0.5)  # cyan color

        # Draw the lines
        for iLine in range(len(self._sphereLines)):
            ogl.glBegin(ogl.GL_LINE_STRIP)
            for iPoint in range(len(self._sphereLines[iLine])):
                v = self._sphereLines[iLine][iPoint]
                if render_front_and_back:
                    ogl.glNormal3f(*v)
                ogl.glVertex3f(*v)
            ogl.glEnd()

        ogl.glFlush()       
        self.update()


    
class SolidSphereItem(pgl.GLGraphicsItem.GLGraphicsItem):
    def __init__(self, 
                 parentItem: 'pgl.GLGraphicsItem.GLGraphicsItem' = None,
                 latitude_degree_increment=5,
                 longitude_degree_increment=5):
        super().__init__()
        
        # make the Sphere's radius slightly smaller than 1.0 to avoid z-fighting with the points on the surface
        self._radius = 0.99
        
        # Compute sphere mesh vertices and triangles
        self._vertices = []
        self._triangles = []
        
        # Create mesh grid of vertices
        latitudes = range(0, 181, latitude_degree_increment)
        longitudes = range(0, 360, longitude_degree_increment)
        
        # Store vertices in a 2D grid for easy indexing
        vertex_grid = {}
        vertex_index = 0
        
        for lat in latitudes:
            for lon in longitudes:
                x, y, z = Latitude_Longitude_to_XYZ(lat, lon)
                x *= self._radius
                y *= self._radius
                z *= self._radius
                self._vertices.append([x, y, z])
                vertex_grid[(lat, lon)] = vertex_index
                vertex_index += 1
        
        # Create triangles connecting adjacent vertices
        lat_list = list(latitudes)
        lon_list = list(longitudes)
        
        for i in range(len(lat_list) - 1):
            for j in range(len(lon_list)):
                lat1 = lat_list[i]
                lat2 = lat_list[i + 1]
                lon1 = lon_list[j]
                lon2 = lon_list[(j + 1) % len(lon_list)]  # Wrap around at 360 degrees
                
                # Get vertex indices
                v1 = vertex_grid[(lat1, lon1)]
                v2 = vertex_grid[(lat1, lon2)]
                v3 = vertex_grid[(lat2, lon1)]
                v4 = vertex_grid[(lat2, lon2)]
                
                # Create two triangles for this quad
                self._triangles.append([v1, v2, v3])
                self._triangles.append([v2, v4, v3])


    def paint(self):
        # Old OpenGL code is deprecated!
        ogl.glMatrixMode(ogl.GL_MODELVIEW)
        ogl.glLoadMatrixf(self.modelViewMatrix().data())
        ogl.glMatrixMode(ogl.GL_PROJECTION)
        ogl.glLoadMatrixf(self.projectionMatrix().data())
        
        ogl.glColor3f(0.3, 0.3, 0.3)  # Dark gray color
        
        # Draw triangles
        ogl.glBegin(ogl.GL_TRIANGLES)
        for triangle in self._triangles:
            for vertex_idx in triangle:
                v = self._vertices[vertex_idx]
                ogl.glVertex3f(*v)
        ogl.glEnd()

        ogl.glFlush()       
        self.update()


    
class PointHistoryItem(pgl.GLGraphicsItem.GLGraphicsItem):
    """ Visualize position history"""
    def __init__(self,
                 position_history: SpherePointSetHistoryModel|None=None,
                 color=(1, 1, 1)):
        super().__init__()

        self._position_history = position_history
        self._color = color

    def set_position_history(self, position_history: SpherePointSetHistoryModel):
        self._position_history = position_history

    def paint(self):
        # Old OpenGL code is deprecated!
        ogl.glMatrixMode(ogl.GL_MODELVIEW)
        ogl.glLoadMatrixf(self.modelViewMatrix().data())
        ogl.glMatrixMode(ogl.GL_PROJECTION)
        ogl.glLoadMatrixf(self.projectionMatrix().data())

        ogl.glLineWidth(3.0)

        if self._position_history is not None and self._position_history.num_point_sets() > 0:
            num_points = self._position_history.get_point_set(0).num_data_points()

            # Iterate through each point index in the data set
            for iPoint in range(num_points):
                # Draw a line for this index's point through each set in the history
                ogl.glBegin(ogl.GL_LINE_STRIP)
                for iSet in range(self._position_history.num_point_sets()):
                    # Fade color from 50% to 100% as we go through the history
                    color_scale = 0.5 + 0.5 * (iSet / self._position_history.num_point_sets())
                    if color_scale > 1.0:
                        color_scale = 1.0
                    ogl.glColor3fv([c * color_scale for c in self._color])

                    sphere_point_set = self._position_history.get_point_set(iSet)
                    sphere_point = sphere_point_set.get_data_point(iPoint)
                    ogl.glVertex3f(*sphere_point.position)
                ogl.glEnd()

        ogl.glFlush()        
        self.update()


class SphereVoronoiItem(pgl.GLGraphicsItem.GLGraphicsItem):
    """ Draw Voronoi diagram on the sphere"""
    def __init__(self,
                 sphere_point_set: SpherePointSet|None=None,
                 vcolor=(0, 1, 0),
                 ccolor=(1, 0, 0)
                 ):
        super().__init__()

        self._sphere_point_set = sphere_point_set
        self._voronoi_color = vcolor
        self._convex_hull_color = ccolor
        self._voronoi = None
        self._tvals = np.linspace(0, 1, num=100)  # for slerp interpolation

    def set_point_data_set(self, sphere_point_set: SpherePointSet):
        self._sphere_point_set = sphere_point_set

    def _compute_voronoi(self):
        """Compute the Voronoi diagram from the sphere point set"""
        if self._sphere_point_set is None or self._sphere_point_set.num_data_points() < 4:
            self._voronoi = None
            # self._ridge_vertices = []
            return
        
        # Extract positions from sphere points
        points = []
        for i in range(self._sphere_point_set.num_data_points()):
            sphere_point = self._sphere_point_set.sphere_points[i]
            points.append(sphere_point.position)
        
        points = np.array(points, dtype=np.float32)
        
        # Compute Voronoi diagram
        try:
            self._voronoi = SphericalVoronoi(points)
            self._voronoi.sort_vertices_of_regions()  # Ensure vertices are in correct order for plotting
            self._convex_hull = ConvexHull(points)

        except Exception as e:
            print(f"Error computing Voronoi diagram: {e}")
            self._voronoi = None

    def paint(self):
        # not enough points to compute a Voronoi diagram
        if self._sphere_point_set is None or self._sphere_point_set.num_data_points() < 4:
            return

        # Old OpenGL code is deprecated!
        ogl.glMatrixMode(ogl.GL_MODELVIEW)
        ogl.glLoadMatrixf(self.modelViewMatrix().data())
        ogl.glMatrixMode(ogl.GL_PROJECTION)
        ogl.glLoadMatrixf(self.projectionMatrix().data())

        ogl.glLineWidth(2.0)
        ogl.glPointSize(5.0)

        self._compute_voronoi() # should compute only when points change...
        # print(f"Vertices: {len(self._voronoi.vertices)}, Regions: {len(self._voronoi.regions)}")

        # Draw Voronoi region edges 
        ogl.glColor3fv(self._voronoi_color)
        for region in self._voronoi.regions:
            n = len(region)
            # print(f"Vertices: {n}, Region: {region}")

            for i in range(n):
                start = self._voronoi.vertices[region][i]
                end = self._voronoi.vertices[region][(i + 1) % n]
                # print(f"Start: {start}, End: {end}")

                result = geometric_slerp(start, end, self._tvals)
                ogl.glBegin(ogl.GL_POINTS)
                for v in result:
                    ogl.glVertex3f(*v)
                ogl.glEnd() 

        # Draw the Convex Hull on the sphere.  Should look like the Platonic Solid

        # Extract pairs of points sharing a region segment
        # The simplices of the Convex Hull represent the Delaunay triangles on the sphere
        try:
            connected_pairs = set()
            for simplex in self._convex_hull.simplices:
                # A Delaunay triangle edge means the two Voronoi cells share a segment
                edges = [(simplex[0], simplex[1]), 
                         (simplex[1], simplex[2]),
                         (simplex[2], simplex[0])]
                for edge in edges:
                    connected_pairs.add(tuple(sorted(edge)))

            # normalize the convex hull vertices
            norm_verts = []
            for i in range(len(self._convex_hull.points)):
                v = self._convex_hull.points[i]
                norm = np.linalg.norm(v)
                norm_verts.append(v / norm if norm > 0 else v)

            ogl.glColor3fv(self._convex_hull_color)
            for startIndex, endIndex in sorted(connected_pairs):
                start = norm_verts[startIndex]
                end = norm_verts[endIndex]
                result = geometric_slerp(start, end, self._tvals)
                ogl.glBegin(ogl.GL_POINTS)
                for v in result:
                    ogl.glVertex3f(*v)
                ogl.glEnd() 

        except Exception as e:
            print(f"Error drawing Convex Hull: {e}")

        ogl.glFlush()        
        self.update()


    

        

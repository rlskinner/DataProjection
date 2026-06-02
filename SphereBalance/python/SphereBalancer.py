import copy
import json
import math
import numpy as np
import pyqtgraph as pg
from PyQt6.QtCore import Qt, QTimer

from SpherePointSet import SpherePointSet, SpherePointSetHistoryModel

class SphereBalancerConfig:
    def __init__(self, method=None):
        # Default values for programmatic construction. JSON input must supply `method`.
        self.dict = {}
        method = method if method is not None else "constant"
        self.setMethod(method)

    def method(self) -> str:
        return self.dict.get("method")
    
    def max_iterations(self) -> int:
        return self.dict.get("max_iterations")
    
    def min_displacement_termination(self) -> float:
        return self.dict.get("min_displacement_termination")

    def max_displacement_per_step(self) -> float:
        return self.dict.get("max_displacement_per_step")
    
    # JSON serialization method
    def to_dict(self):
        return self.dict
    
    # Create SphereBalancerConfig from JSON string
    @staticmethod
    def from_json(json_str):
        data = json.loads(json_str)
        return SphereBalancerConfig.from_dict(data)
    
    # Create SphereBalancerConfig from JSON file
    @staticmethod
    def from_json_file(filename):
        with open(filename, 'r') as f:
            data = json.load(f)
        return SphereBalancerConfig.from_dict(data)
    
    # JSON deserialization method
    @staticmethod
    def from_dict(data):
        cfg = SphereBalancerConfig()
        # Require JSON input to define the method explicitly
        if "method" not in data:
            raise ValueError("SphereBalancerConfig.from_dict: JSON input must define 'method'")

        # Call setMethod first so it can initialize dependent defaults
        cfg.setMethod(data["method"])

        # Apply remaining attributes from JSON (they may override the method-derived defaults)
        for k, v in data.items():
            if k == "method":
                continue
            cfg.dict[k] = v

        return cfg

    def setMethod(self, method: str):
        # Normalize accepted method names and validate
        valid = {"constant", "oneOverR", "oneOverRSquared"}
        if method not in valid:
            raise ValueError(f"Invalid method '{method}'. Valid methods: {sorted(valid)}")

        # Store the method
        self.dict["method"] = method

        # Initialize dependent defaults based on the method
        if method == "constant":
            # gentler scaling, larger per-step moves allowed
            self.dict["min_displacement_termination"] = 1e-3
            self.dict["max_displacement_per_step"] = 0.05
            self.dict["max_iterations"] = 100   # unused
        elif method == "oneOverR":
            # stronger attraction for close pairs -> smaller steps and tighter termination
            self.dict["min_displacement_termination"] = 1e-4
            self.dict["max_displacement_per_step"] = 0.02
            self.dict["max_iterations"] = 100   # unused
        elif method == "oneOverRSquared":
            # very strong attraction for close pairs -> very small steps
            self.dict["min_displacement_termination"] = 1e-5
            self.dict["max_displacement_per_step"] = 0.01
            self.dict["max_iterations"] = 100   # unused
    
    # Method to save config to JSON string
    def to_json(self):
        return json.dumps(self.dict, indent=2)
    
    # Method to save config to JSON file
    def to_json_file(self, filename):
        with open(filename, 'w') as f:
            json.dump(self.dict, f, indent=2) 


class SphereBalancer:
    def __init__(self, config : SphereBalancerConfig=None):
        self._config = SphereBalancerConfig() if config is None else config
        self._sphere_point_set = None   # The SpherePointSet we are balancing
        self._sphere_point_history = None  # History of point position
        self._sum_point_displacements = None # Accumulate displacements for each point
        self._timer = None
    
    def setSpherePointSet(self, sphere_point_set : SpherePointSet=None):
        self._sphere_point_set = sphere_point_set  
        self._sphere_point_history = SpherePointSetHistoryModel()
        if self._sphere_point_set is not None:
            # create scratch array of positions
            self._sum_point_displacements = [np.zeros(3) for _ in range(self._sphere_point_set.num_data_points())]

    def get_sphere_point_set(self):
        return self._sphere_point_set

    def get_position_history(self):
        return self._sphere_point_history
    
    def run(self):
        self._timer = QTimer()
        self._timer.timeout.connect(self.idle_run)
        self._timer.start(200)

    def idle_run(self):
        if self._sphere_point_set is None:
            return
        
        if not self.next():
            print("Balancing complete")
            self._timer.stop()
            return

    def max_iterations(self):
        return self._config.max_iterations()
    
    def min_displacement_termination(self) -> float:
        return self._config.min_displacement_termination()
    
    def next(self) -> bool:
        # Perform the next balancing step

        # Save a copy of the current point positions to the history
        self._sphere_point_history.append_point_set(self._sphere_point_set.Clone())

        # Notify the model that we are about to change data
        self._sphere_point_set.beginResetModel()

        # Initialize
        for i in range(len(self._sum_point_displacements)):
            self._sum_point_displacements[i].fill(0.0)

        for i in range(self._sphere_point_set.num_data_points()-1):
            for j in range(i+1, self._sphere_point_set.num_data_points()):
                self.find_displacements_to_balance_pair(i, j)

        # Find the maximum displacement and compute a scale to meet the restrictions
        max_displacement = 0.0
        for i in range(self._sphere_point_set.num_data_points()):
            max_displacement = max(max_displacement, np.linalg.norm(self._sum_point_displacements[i]))  

        # If the maximum displacement exceeds the configured maximum, 
        # scale down all displacements to hit the max
        scale = 0.1 # default scale per iteration
        if max_displacement > self._config.max_displacement_per_step():
            scale *= self._config.max_displacement_per_step() / max_displacement

        # Add the scaled displacements and apply to the positions and normalize back to the sphere
        for i in range(self._sphere_point_set.num_data_points()):
            self._sphere_point_set.get_data_point(i).position += scale*self._sum_point_displacements[i]
            self._sphere_point_set.get_data_point(i).position /= np.linalg.norm(self._sphere_point_set.get_data_point(i).position)
            if i == 0:
                print(f"new position for point {i}: {self._sphere_point_set.get_data_point(i).position}, ({self._sphere_point_set.get_data_point(i).name})")
        
        self._sphere_point_set.endResetModel()  # finished changing data, notify the model
        print(f"max displacement: {max_displacement}, scale: {scale}")
        return max_displacement > self.min_displacement_termination() 

    def find_displacements_to_balance_pair(self, i, j):
        p_i = self._sphere_point_set.get_data_point(i)
        p_j = self._sphere_point_set.get_data_point(j)

        # Angle (arc length) between the points -> displacement arc length
        # fitness is ignored for now.  It could be used to scale the arc displacement differently for p_i and p_j
        arc_length = np.arccos(np.clip(np.dot(p_i.position, p_j.position), -1.0, 1.0))
        arc_displacement_per_point = (math.pi - arc_length) / 2

        # print(f"arc_length: {arc_length}")
        # print(f"arc_displacement_per_point: {arc_displacement_per_point}")  

        # Incorporate distance affects on repulsion
        arc_displacement_per_point *= self.calc_arc_distance_scale(arc_length)

        # Normal vector p_i x p_j
        p_i_j_normal = np.cross(p_i.position, p_j.position)
        norm = np.linalg.norm(p_i_j_normal)
        if norm == 0:
            return #points are already opposite each other
        p_i_j_normal /= norm
        # print(f"normalized p_i_j_normal: {p_i_j_normal}")

        # The i and j displacement directions are perpindicular to the normal vector
        p_i_displacement_direction = np.cross(p_i.position, p_i_j_normal)
        p_j_displacement_direction = np.cross(p_i_j_normal, p_j.position)
        # print(f"p_i_displacement_direction: {p_i_displacement_direction}")
        # print(f"p_j_displacement_direction: {p_j_displacement_direction}")  

        # The displacement directions are normal vectors,
        # so the displacements are scaled by the arc displacement
        p_i_displacement = arc_displacement_per_point * p_i_displacement_direction
        p_j_displacement = arc_displacement_per_point * p_j_displacement_direction
        # print(f"p_i_displacement: {p_i_displacement}")
        # print(f"p_j_displacement: {p_j_displacement}")

        # Accumulate the pairwise displacements
        self._sum_point_displacements[i] += p_i_displacement
        self._sum_point_displacements[j] += p_j_displacement
        

        # # Interesting.  The following was AI generated:  
        # # Compute the difference in fitness
        # fitness_diff = p_i.fitness - p_j.fitness

        # # Compute the direction vector from p_i to p_j
        # direction = p_j.position - p_i.position
        # distance = np.linalg.norm(direction)u

        # if distance > 0:
            # # Normalize the direction vector
            # direction /= distance

            # # Compute the movement based on fitness difference and distance
            # movement = self.cfg.tolerance() * fitness_diff / (distance + 1e-8)  # Add small value to avoid division by zero

            # # Update scratch positions
            # self.scratch_positions[i] += movement * direction
            # self.scratch_positions[j] -= movement * direction

            # # Track maximum movement for convergence check
            # self.max_movement = max(self.max_movement, abs(movement)) # Return False when balancing is complete
        
    def calc_arc_distance_scale(self, arc_length: float) -> float:
        """ Compute the correct scale factor for constant, 1/R, and 1/R^2 force equations """
        if False:
            # convert radians -> degrees
            arc_length = np.degrees(arc_length)

        if self._config.method() == "oneOverR":
            return 1 / arc_length
        elif self._config.method() == "oneOverRSquared":
            return 1 / (arc_length * arc_length)

        return 1.0 # constant force isn't reduced by the distance apart


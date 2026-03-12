"""
Emotion Analyzer Service
Handles facial expression recognition using the Swin Transformer model
"""

import torch
import torch.nn.functional as F
from torchvision import transforms
from PIL import Image
import io
import os
from typing import Dict, List, Tuple
import numpy as np

from models.swin_transformer import CustomSwinTransformer


class EmotionAnalyzer:
    """Service for analyzing facial expressions from images"""
    
    def __init__(self, model_path: str = None):
        """
        Initialize the emotion analyzer
        
        Args:
            model_path: Path to the trained model weights
        """
        self.device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
        # Use pretrained=True for the backbone as a better fallback if weights are missing
        self.model = CustomSwinTransformer(pretrained=True, num_classes=7)
        
        # Load the pre-trained model
        if model_path is None:
            model_path = os.path.join(
                os.path.dirname(__file__),
                '..',
                'models',
                'best_model.pth'
            )

        is_model_loaded = False
        if model_path:
            if not os.path.exists(model_path):
                print(f"Warning: Model not found at {model_path}")
            elif os.path.getsize(model_path) == 0:
                print(f"Warning: Model file at {model_path} is EMPTY (0 bytes).")
                print("Likely due to Git LFS skipping weights or a corrupted download.")
            else:
                try:
                    print(f"Loading model from {model_path}")
                    # weights_only=False because Swin Transformer might use complex types in pickle
                    checkpoint = torch.load(model_path, map_location=self.device, weights_only=False)
                    
                    # Handle both wrapped and unwrapped state_dict formats
                    if isinstance(checkpoint, dict):
                        if 'state_dict' in checkpoint:
                            state_dict = checkpoint['state_dict']
                        elif 'model_state_dict' in checkpoint:
                            state_dict = checkpoint['model_state_dict']
                        else:
                            # Assume the checkpoint is the state_dict itself
                            state_dict = checkpoint
                    else:
                        state_dict = checkpoint
                    
                    self.model.load_state_dict(state_dict, strict=False)
                    is_model_loaded = True
                    print("Model loaded successfully!")
                except Exception as e:
                    import traceback
                    print(f"Error loading model weights: {e}")
                    print(f"Traceback: {traceback.format_exc()}")
                    print("Falling back to ImageNet-pretrained backbone.")

        if not is_model_loaded:
            print("Using ImageNet-pretrained backbone with random classifier.")
            print("Results may not be accurate for facial expression recognition.")
        
        self.model.to(self.device)
        self.model.eval()
        
        # Image preprocessing transforms
        self.transform = transforms.Compose([
            transforms.Resize((224, 224)),
            transforms.Grayscale(num_output_channels=3),  # Convert grayscale to RGB
            transforms.ToTensor(),
            transforms.Normalize(mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225])
        ])
        
        # Emotion to mental health mapping
        self.emotion_mental_health_scores = {
            'Happy': 10,
            'Surprise': 7,
            'Neutral': 5,
            'Fear': -5,
            'Sad': -7,
            'Angry': -8,
            'Disgust': -6
        }
    
    def preprocess_image(self, image_bytes: bytes) -> torch.Tensor:
        """
        Preprocess image for model input
        
        Args:
            image_bytes: Raw image bytes
            
        Returns:
            Preprocessed image tensor
        """
        image = Image.open(io.BytesIO(image_bytes))
        
        # Convert RGBA to RGB if necessary
        if image.mode == 'RGBA':
            image = image.convert('RGB')
        
        # Apply transforms
        image_tensor = self.transform(image)
        
        # Add batch dimension
        image_tensor = image_tensor.unsqueeze(0)
        
        return image_tensor
    
    def analyze_emotion(self, image_bytes: bytes) -> Dict:
        """
        Analyze emotion from an image
        
        Args:
            image_bytes: Raw image bytes
            
        Returns:
            Dictionary containing emotion analysis results
        """
        try:
            # Preprocess image
            image_tensor = self.preprocess_image(image_bytes)
            image_tensor = image_tensor.to(self.device)
            
            # Perform inference
            with torch.no_grad():
                outputs = self.model(image_tensor)
                probabilities = F.softmax(outputs, dim=1)
                confidence, predicted = torch.max(probabilities, 1)
                
                # Get all emotion probabilities
                all_probabilities = probabilities[0].cpu().numpy()
            
            # Get predicted emotion
            predicted_idx = predicted.item()
            predicted_emotion = self.model.get_emotion_label(predicted_idx)
            confidence_score = confidence.item()
            
            # Create emotion distribution
            emotion_distribution = {}
            for idx, prob in enumerate(all_probabilities):
                emotion = self.model.get_emotion_label(idx)
                emotion_distribution[emotion] = float(prob)
            
            # Calculate mental health score
            mental_health_score = self._calculate_mental_health_score(emotion_distribution)
            
            # Generate recommendation
            recommendation = self._generate_recommendation(
                predicted_emotion, 
                confidence_score, 
                mental_health_score
            )
            
            return {
                'success': True,
                'predicted_emotion': predicted_emotion,
                'confidence': round(confidence_score, 4),
                'emotion_distribution': emotion_distribution,
                'mental_health_score': mental_health_score,
                'recommendation': recommendation
            }
            
        except Exception as e:
            return {
                'success': False,
                'error': str(e)
            }
    
    def _calculate_mental_health_score(self, emotion_distribution: Dict[str, float]) -> Dict:
        """
        Calculate mental health score based on emotion distribution
        
        Args:
            emotion_distribution: Dictionary of emotions and their probabilities
            
        Returns:
            Mental health score and status
        """
        # Weighted score based on emotion probabilities
        weighted_score = sum(
            prob * self.emotion_mental_health_scores.get(emotion, 0)
            for emotion, prob in emotion_distribution.items()
        )
        
        # Normalize to 0-100 scale
        normalized_score = ((weighted_score + 10) / 20) * 100
        normalized_score = max(0, min(100, normalized_score))
        
        # Determine status
        if normalized_score >= 70:
            status = "Positive"
            message = "Your emotional state appears positive and healthy."
        elif normalized_score >= 40:
            status = "Neutral"
            message = "Your emotional state appears balanced."
        else:
            status = "Concerning"
            message = "Your emotional state may need attention. Consider seeking support."
        
        return {
            'score': round(normalized_score, 2),
            'status': status,
            'message': message
        }
    
    def _generate_recommendation(
        self, 
        emotion: str, 
        confidence: float, 
        mental_health_score: Dict
    ) -> str:
        """
        Generate personalized recommendation based on detected emotion
        
        Args:
            emotion: Detected emotion
            confidence: Confidence score
            mental_health_score: Mental health score dictionary
            
        Returns:
            Recommendation message
        """
        recommendations = {
            'Happy': "Great to see you're feeling positive! Keep engaging in activities that bring you joy.",
            'Surprise': "You seem surprised! Take a moment to process your emotions.",
            'Neutral': "Your emotional state seems balanced. Continue monitoring your feelings.",
            'Fear': "You may be experiencing anxiety or fear. Consider deep breathing exercises or talking to someone you trust.",
            'Sad': "You appear to be feeling down. It's okay to feel this way. Consider reaching out to friends, family, or a mental health professional.",
            'Angry': "You seem to be experiencing anger. Try taking a break, practicing mindfulness, or engaging in physical activity to release tension.",
            'Disgust': "You may be experiencing discomfort. Identify the source and consider addressing it or seeking support."
        }
        
        base_recommendation = recommendations.get(
            emotion, 
            "Continue monitoring your emotional well-being."
        )
        
        # Add confidence-based note
        if confidence < 0.5:
            base_recommendation += " (Note: The detection confidence is low, so this may not be entirely accurate.)"
        
        return base_recommendation


# Global analyzer instance
_analyzer_instance = None


def get_emotion_analyzer() -> EmotionAnalyzer:
    """Get or create the global emotion analyzer instance"""
    global _analyzer_instance
    if _analyzer_instance is None:
        _analyzer_instance = EmotionAnalyzer()
    return _analyzer_instance
